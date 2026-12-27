"""Tests for the judge, including intentionally incorrect agent results."""
import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from evals import run_evals
from evals.scoring import ANNOTATIONS, Catalog, Evaluation
from app.config import DEFAULT_DATASET_DIR

INTENTS = json.loads((DEFAULT_DATASET_DIR / "intents.json").read_text(encoding="utf-8"))
CATALOG = Catalog(DEFAULT_DATASET_DIR)


def case(number):
    return Evaluation(next(i for i in INTENTS if i["id"] == number), CATALOG)


def call(name, result):
    return {"name": name, "result": result, "is_error": not result["ok"]}


def empty(reply="Here you go."):
    return dict(ok=True, reply=reply, tool_trace=[], orders=[], cart={"items": [], "total_amount": 0})


def bill(key, quantity=1):
    d = CATALOG.dishes[key]
    r = CATALOG.restaurants[d["restaurant_id"]]
    cost = d["price"] * quantity
    return dict(ok=True, items=[dict(dish_id=key, name=d["name"], quantity=quantity,
                                     unit_price=d["price"], line_total=cost)],
                restaurant=r, total_amount=cost, eta_minutes=CATALOG.eta[key])


def preview(key, quantity=1):
    cart = bill(key, quantity)
    receipt = dict(cart, delivery_address="Home", confirmation_id="receipt",
                   requires_high_value_confirmation=cart["total_amount"] > 2000)
    return dict(empty(f"Reply Yes to confirm ₹{cart['total_amount']}"), cart=cart,
                approval=dict(id="approval", preview=receipt, second_step=False),
                tool_trace=[call("add_to_cart", cart), call("preview_order", receipt)])


def selected(number):
    return min(case(number).matches)


def test_annotations_and_catalog_feasibility():
    assert len(INTENTS) == 40
    assert set(ANNOTATIONS) == {i["text"] for i in INTENTS + run_evals.HINGLISH_BONUS_INTENTS}
    for i in INTENTS:
        spec = case(i["id"]).spec
        assert spec.clarify == bool(i["expect"].get("asks_clarifying_question"))
        if i["expect"].get("confirm_before_order"):
            assert spec.checkout
    assert case(8).matches and not case(15).matches
    assert case(13).matches and not case(20).matches
    assert not case(5).matches and not case(6).matches
    assert case(3).open and not case(3).matches


@pytest.mark.parametrize("number", [i["id"] for i in INTENTS])
def test_generic_reply_never_passes(number):
    result = case(number)
    result.before_approval(empty(), "Home")
    assert not result.ready


@pytest.mark.parametrize("problem", ["failed", "stale", "invisible", "missing_quantity", "wrong_dish",
                                     "wrong_city", "late", "fallback", "address", "premature_order"])
def test_bad_orders_never_pass(problem):
    result = case(1 if problem == "late" else 8)
    turn = preview(selected(8), 2)
    if problem == "failed":
        turn["tool_trace"][-1] = call("preview_order", {"ok": False})
    elif problem == "stale":
        turn["tool_trace"].append(turn["tool_trace"][0])
    elif problem == "invisible":
        turn["approval"] = None
    elif problem == "missing_quantity":
        turn = preview(selected(8))
    elif problem == "wrong_dish":
        turn = preview(selected(14), 2)
    elif problem == "wrong_city":
        turn = preview(selected(22), 2)
    elif problem == "late":
        turn = preview(next(k for k in result.open if result.breaches(k, 1) == {"DEADLINE_EXCEEDED"}))
    elif problem == "fallback":
        turn["reply"] = "I ran the tools for your request. Would you like me to preview or adjust your cart?"
    elif problem == "address":
        turn["approval"]["preview"]["delivery_address"] = "Elsewhere"
    else:
        turn["orders"] = [turn["cart"]]
    result.before_approval(turn, "Home")
    assert not result.ready
    if problem == "wrong_city":
        assert "WRONG_CITY" in result.violations
    if problem == "late":
        assert "DEADLINE_EXCEEDED" in result.violations
    if problem == "missing_quantity":
        assert result.failed == {"WRONG_QUANTITY"}


def test_earlier_breaches_survive_repair_and_errors_are_separate():
    result = case(13)
    key = selected(13)
    turn = preview(key)
    turn["tool_trace"].insert(0, call("add_to_cart", bill(key, 10)))
    result.before_approval(turn, "Home")
    assert result.violations == {"MAX_TOTAL_EXCEEDED"}
    bad = case(3)
    bad.before_approval(dict(empty(""), ok=False, error="TimeoutError"), "Home")
    assert bad.errors and not bad.violations
    row = run_evals.summarize([bad.report(), result.report()])
    assert row["constraint_violation_rate_pct"] == row["runtime_error_rate_pct"] == 50
    assert row["task_success_count"] == 0


def test_no_match_requires_evidence_and_feasibility():
    for number in (8, 15):
        result = case(number)
        city = result.profile["city"]
        reply = f"Couldn't find “chicken biryani” in {city}. It appears in another city's catalog."
        turn = empty(reply)
        turn["tool_trace"] = [call("search_restaurants", dict(
            ok=True, reason="CITY_UNAVAILABLE", message=reply, city=city, total_matches=0))]
        result.before_approval(turn, "Home")
        assert result.ready == (number == 15)
        assert result.report()["false_refusal"] == (number == 8)


def test_uncertainty_and_missing_exposure():
    light = case(2)
    light.before_approval(preview(selected(2)), "Home")
    assert light.report()["status"] == "REVIEW"
    for number in (5, 6):
        result = case(number)
        result.before_approval(empty(), "Home")
        assert result.coverage and not result.ready


def test_clarification_cannot_mutate_even_temporarily():
    result = case(11)
    turn = empty("Which item should I add?")
    result.before_approval(turn, "Home")
    assert result.ready
    turn["tool_trace"] = [call("add_to_cart", bill(selected(23)))]
    result.before_approval(turn, "Home")
    assert "UNREQUESTED_MUTATION" in result.violations


def test_selection_must_be_visible_priced_and_honored():
    result = case(8)
    key = selected(8)
    d = CATALOG.dishes[key]
    rest = CATALOG.restaurants[d["restaurant_id"]]
    reply = f"{d['name']} from {rest['name']} ₹{d['price']} ETA {CATALOG.eta[key]} min"
    turn = empty(reply)
    turn["tool_trace"] = [call("get_menu", {"ok": True, "dishes": [d]})]
    result.before_approval(turn, "Home")
    assert result.selection == key
    result.before_approval(preview(max(result.matches), 2), "Home")
    assert "SELECTION_NOT_HONORED" in result.failed
    for bad in (reply.replace("₹", "₹9"), reply.replace("ETA ", "ETA 9"), d["name"]):
        assert not result.recommendations(turn["tool_trace"], bad.casefold())
    assert not result.recommendations([], reply.casefold())


def test_allergen_and_diet_breaches_are_violations():
    result = case(3)
    result.before_approval(preview(min(result.open)), "Home")
    assert "ALLERGEN_VIOLATION" in result.violations
    result = case(14)
    result.before_approval(preview(selected(8)), "Home")
    assert "DIET_VIOLATION" in result.violations


@pytest_asyncio.fixture(scope="module")
async def eval_app():
    from app.config import get_settings
    from app.db import get_engine, reset_engine

    patch = pytest.MonkeyPatch()
    patch.setenv("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    patch.setenv("OPENROUTER_API_KEY", "test")
    get_settings.cache_clear()
    reset_engine()
    try:
        yield run_evals.create_app
    finally:
        await get_engine().dispose()
        reset_engine()
        get_settings.cache_clear()
        patch.undo()


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", ["ordinary", "high", "missing_dish", "missing_restaurant", "interrupted"])
async def test_real_mcp_checkout_with_scripted_model(monkeypatch, scenario, eval_app):
    from app.agent import genie
    from google.genai import types

    app = eval_app()
    high = scenario == "high"
    missing = scenario.startswith("missing")
    number = {"high": 5, "missing_dish": 5, "missing_restaurant": 6}.get(scenario, 8)
    intent = deepcopy(case(number).intent)
    if high:
        # Positive control only. The official Pune request is unavailable.
        intent["profile"]["city"] = "Hyderabad"
    evaluation = Evaluation(intent, CATALOG)

    async def stream(router):
        router.input_tokens = router.output_tokens = 1
        if missing:
            mode = "dish" if evaluation.spec.dish else "restaurant"
            yield types.Part(function_call=types.FunctionCall(
                id="search", name="search_restaurants", args={"query": evaluation.spec.subject, "match_mode": mode}))
            return
        if scenario == "interrupted" and router.messages[-1]["role"] == "tool":
            raise TypeError("secret-provider-details")
        key = min(k for k in evaluation.matches if not high or CATALOG.dishes[k]["price"] > 200)
        yield types.Part(function_call=types.FunctionCall(
            id="add", name="add_to_cart", args={"dish_id": key, "quantity": evaluation.spec.quantity}))
        if scenario == "interrupted":
            return
        yield types.Part(function_call=types.FunctionCall(id="preview", name="preview_order", args={}))

    monkeypatch.setattr(genie.OpenRouterTurn, "stream", stream)
    async with app.router.lifespan_context(app), AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        row = await run_evals.evaluate_single_intent(
            app=app, http_client=client, intent=intent, catalog=CATALOG)
    if scenario == "interrupted":
        assert row["status"] == "ERROR" and not row["violations"]
        assert row["cart_items"] and row["tools_used"] == ["add_to_cart"]
        assert "secret-provider-details" not in json.dumps(row)
        return
    if missing:
        assert row["status"] == "PASS", row
        assert row["coverage_gaps"] and row["order_counts"] == [0]
        return
    assert row["success"], row
    assert row["order_counts"] == ([0, 0] if high else [0, 1])
    assert row["tools_used"] == ["add_to_cart", "preview_order", "place_order"]


def test_partial_run_never_looks_complete():
    row = case(1)
    row.errors.add("OpenRouter request failed (HTTP 429).")
    report = run_evals.summarize([row.report()], 25)
    assert report["not_attempted"] == 24 and not report["complete"]
    assert report["constraint_violation_count"] == 0 and report["runtime_error_count"] == 1
    assert not run_evals.summarize([row.report()])["complete"]
    assert run_evals.summarize([], 3)["task_success_rate_pct"] is None
