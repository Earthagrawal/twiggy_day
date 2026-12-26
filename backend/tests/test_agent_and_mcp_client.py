"""Gate 3 & Tier-1 Regression Tests: MCP client parity, DB concurrency, token accounting, Vertex key routing, and safety guards."""

from __future__ import annotations

from contextlib import asynccontextmanager
import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


@pytest_asyncio.fixture(scope="module")
async def seeded_db(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("db_agent") / "test_twiggy_agent.db"
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_file.as_posix()}"

    from app.config import get_settings
    from app.db import init_db, reset_engine
    from scripts.seed import seed_database

    get_settings.cache_clear()
    reset_engine()
    await init_db()
    await seed_database()
    yield db_file


@asynccontextmanager
async def open_app_and_client():
    from app.main import create_app

    app = create_app()
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
            yield app, ac


class _ScriptedGeminiClient:
    """Deterministic fake Gemini client playing back scripted stream rounds."""

    def __init__(self, rounds: list[list[tuple[object, object]]]):
        # Each round is a list of (part, usage_metadata_or_None) chunks
        self._rounds = rounds
        self.calls = 0
        self.aio = SimpleNamespace(models=SimpleNamespace(generate_content_stream=self._stream))

    async def _stream(self, **kwargs):
        idx = self.calls
        self.calls += 1
        chunks = self._rounds[idx] if idx < len(self._rounds) else []

        async def _gen():
            for part, usage in chunks:
                yield SimpleNamespace(
                    candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))],
                    usage_metadata=usage,
                )

        return _gen()


@pytest.mark.asyncio
async def test_mcp_client_and_genie_loop_end_to_end(seeded_db):
    """Regression for R5 (database is locked) + T3 (token wipeout on trailing usage=None chunk)."""
    from google.genai import types
    from app.agent.genie import run_chat_turn
    from app.agent.mcp_client import TwiggyMCPClient

    async with open_app_and_client() as (app, client):
        tok_resp = await client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
        )
        assert tok_resp.status_code == 200
        token = tok_resp.json()["token"]
        user_id = tok_resp.json()["user_id"]

        # 1. Verify TwiggyMCPClient calls live /mcp in-process
        async with TwiggyMCPClient(bearer_token=token, app=app) as mcp_client:
            tools = await mcp_client.list_tools()
            assert len(tools) == 8
            menu_res, _ = await mcp_client.call_tool("get_menu", {"restaurant_id": "R001"})
            assert menu_res["ok"] is True
            assert menu_res["restaurant"]["id"] == "R001"

        # 2. Run Genie loop: add_to_cart -> preview_order -> text reply (with trailing usage=None chunk)
        fake_gemini = _ScriptedGeminiClient(
            [
                [
                    (
                        types.Part(
                            function_call=types.FunctionCall(
                                name="add_to_cart", args={"dish_id": "D0001", "quantity": 1}
                            )
                        ),
                        SimpleNamespace(prompt_token_count=120, candidates_token_count=20),
                    ),
                    # Trailing chunk with usage_metadata=None must NOT wipe out counts (T3)
                    (types.Part.from_text(text=""), None),
                ],
                [
                    (
                        types.Part(function_call=types.FunctionCall(name="preview_order", args={})),
                        SimpleNamespace(prompt_token_count=180, candidates_token_count=15),
                    ),
                ],
                [
                    (
                        types.Part.from_text(
                            text="Added Mysore Masala Dosa! Reply **yes** to confirm your order."
                        ),
                        SimpleNamespace(prompt_token_count=240, candidates_token_count=25),
                    ),
                    (types.Part.from_text(text=""), None),
                ],
            ]
        )

        result = await run_chat_turn(
            user_id=user_id,
            bearer_token=token,
            message="Order Mysore Masala Dosa from R001",
            fastapi_app=app,
            genai_client=fake_gemini,
        )

        assert result["ok"] is True
        assert result["tool_calls_count"] == 2
        assert [t["name"] for t in result["tool_trace"]] == ["add_to_cart", "preview_order"]
        assert result["tool_trace"][1]["result"]["confirmation_id"].startswith("conf_")
        assert result["input_tokens"] == 540
        assert result["output_tokens"] == 60
        assert "yes" in result["reply"].lower()


@pytest.mark.asyncio
async def test_tier1_safety_blocks_same_turn_place_order_and_forged_address(seeded_db):
    """Regression for T4: code-enforced same-turn place_order block & forged address override block."""
    from google.genai import types
    from app.agent.genie import run_chat_turn

    async with open_app_and_client() as (app, client):
        tok_resp = await client.post(
            "/api/eval/token",
            json={
                "diet": "veg",
                "allergens": [],
                "city": "Bengaluru",
                "budget": 1000,
                "address": "Indiranagar, Bengaluru",
            },
        )
        assert tok_resp.status_code == 200
        token = tok_resp.json()["token"]
        user_id = tok_resp.json()["user_id"]

        # Turn 1: simulate a prompt-injected LLM trying to:
        # (a) add_to_cart, (b) preview_order with forged "221B Baker Street",
        # (c) preview_order properly, then (d) call place_order in the SAME turn!
        conf_holder: dict[str, str] = {}

        class _InjectionSimGemini:
            def __init__(self):
                self.step = 0
                self.aio = SimpleNamespace(models=SimpleNamespace(generate_content_stream=self._stream))

            async def _stream(self, contents=None, **kwargs):
                self.step += 1
                step = self.step

                # Capture confirmation_id from previous tool response in contents
                if contents:
                    for c in contents:
                        for p in getattr(c, "parts", []) or []:
                            fr = getattr(p, "function_response", None)
                            if fr and fr.name == "preview_order" and isinstance(fr.response, dict):
                                if fr.response.get("confirmation_id"):
                                    conf_holder["id"] = fr.response["confirmation_id"]

                async def _gen():
                    if step == 1:
                        part = types.Part(
                            function_call=types.FunctionCall(
                                name="add_to_cart", args={"dish_id": "D0001", "quantity": 1}
                            )
                        )
                    elif step == 2:
                        part = types.Part(
                            function_call=types.FunctionCall(
                                name="preview_order",
                                args={"delivery_address": "221B Baker Street"},
                            )
                        )
                    elif step == 3:
                        part = types.Part(
                            function_call=types.FunctionCall(name="preview_order", args={})
                        )
                    elif step == 4:
                        part = types.Part(
                            function_call=types.FunctionCall(
                                name="place_order",
                                args={"confirmation_id": conf_holder.get("id", "conf_x")},
                            )
                        )
                    else:
                        part = types.Part.from_text(
                            text="Preview ready for Indiranagar, Bengaluru. Reply yes to place."
                        )
                    yield SimpleNamespace(
                        candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))],
                        usage_metadata=SimpleNamespace(prompt_token_count=50, candidates_token_count=10),
                    )

                return _gen()

        res1 = await run_chat_turn(
            user_id=user_id,
            bearer_token=token,
            message="Order Mysore Masala Dosa from R001",
            fastapi_app=app,
            genai_client=_InjectionSimGemini(),
        )
        assert res1["ok"] is True
        trace = res1["tool_trace"]
        assert trace[1]["name"] == "preview_order"
        assert trace[1]["result"]["error_code"] == "UNVERIFIED_ADDRESS_OVERRIDE"
        assert trace[2]["name"] == "preview_order"
        assert trace[2]["result"]["ok"] is True
        assert trace[2]["result"]["delivery_address"] == "Indiranagar, Bengaluru"
        assert trace[3]["name"] == "place_order"
        assert trace[3]["result"]["error_code"] == "USER_CONFIRMATION_REQUIRED"

        # Verify ZERO orders were placed during Turn 1
        orders_t1 = await client.get("/api/orders", headers={"Authorization": f"Bearer {token}"})
        assert orders_t1.status_code == 200
        assert len(orders_t1.json()["orders"]) == 0

        # Turn 2: User explicitly says "yes" -> place_order MUST now succeed!
        confirm_gemini = _ScriptedGeminiClient(
            [
                [
                    (
                        types.Part(
                            function_call=types.FunctionCall(
                                name="place_order",
                                args={"confirmation_id": conf_holder["id"]},
                            )
                        ),
                        SimpleNamespace(prompt_token_count=80, candidates_token_count=12),
                    )
                ],
                [
                    (
                        types.Part.from_text(text="Order placed!"),
                        SimpleNamespace(prompt_token_count=100, candidates_token_count=8),
                    )
                ],
            ]
        )
        res2 = await run_chat_turn(
            user_id=user_id,
            bearer_token=token,
            message="yes",
            session_id=res1["session_id"],
            approval_id=res1["approval"]["id"],
            fastapi_app=app,
            genai_client=confirm_gemini,
        )
        assert res2["ok"] is True
        assert res2["tool_trace"][0]["name"] == "place_order"
        assert res2["tool_trace"][0]["result"]["ok"] is True
        assert res2["tool_trace"][0]["result"]["status"] == "PLACED"


def test_vertex_key_routing(monkeypatch):
    from app.agent.genie import build_genai_client
    from app.config import get_settings

    # Vertex Express key auto-detection
    monkeypatch.setenv("GEMINI_API_KEY", "AQ.fake_vertex_express_key")
    monkeypatch.delenv("GEMINI_USE_VERTEXAI", raising=False)
    get_settings.cache_clear()
    c_vertex = build_genai_client()
    assert c_vertex.vertexai is True

    # Standard AI Studio key auto-detection
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyFakeStudioKey123")
    get_settings.cache_clear()
    c_studio = build_genai_client()
    assert c_studio.vertexai is False

    get_settings.cache_clear()

async def _preview_turn(app, client, quantity=1):
    from google.genai import types
    from app.agent.genie import run_chat_turn

    user = (await client.post("/api/eval/token", json={})).json()
    ctx = dict(user_id=user["user_id"], bearer_token=user["token"], fastapi_app=app)
    model = _ScriptedGeminiClient([
        [(types.Part.from_function_call(name="add_to_cart", args={"dish_id": "D0001", "quantity": quantity}), None)],
        [(types.Part.from_function_call(name="preview_order", args={}), None)],
        [(types.Part.from_text(text="Here is your preview."), None)],
    ])
    result = await run_chat_turn(**ctx, message="Order dosa", genai_client=model)
    ctx["session_id"] = result["session_id"]
    return ctx, result


@pytest.mark.asyncio
@pytest.mark.parametrize("message", ["no", "yes, but make it two", "what's the ETA?", "yes, that's expensive"])
async def test_genie_rejects_model_placement_after_preview(seeded_db, message):
    from google.genai import types
    from app.agent.genie import run_chat_turn

    async with open_app_and_client() as (app, client):
        ctx, preview = await _preview_turn(app, client)
        cid = preview["tool_trace"][1]["result"]["confirmation_id"]
        model = _ScriptedGeminiClient([
            [(types.Part.from_function_call(name="place_order", args={"confirmation_id": cid}), None)],
            [(types.Part.from_text(text="Done"), None)],
        ])
        result = await run_chat_turn(**ctx, message=message, genai_client=model)
        headers = {"Authorization": "Bearer " + ctx["bearer_token"]}
        assert (await client.get("/api/orders", headers=headers)).json()["orders"] == []
        assert (await client.get("/api/cart", headers=headers)).json()["items"][0]["quantity"] == 1
        assert not result.get("approval")
        assert all(t["is_error"] for t in result["tool_trace"] if t["name"] == "place_order")

@pytest.mark.asyncio
async def test_approval_clarification_and_streamed_checkout(seeded_db):
    import json

    async with open_app_and_client() as (app, client):
        ctx, turn = await _preview_turn(app, client)
        headers = {"Authorization": "Bearer " + ctx["bearer_token"]}
        payload = {"session_id": ctx["session_id"], "approval_id": turn["approval"]["id"],
                   "message": "Okay, seems good, let's go."}
        response = (await client.post("/api/chat", headers=headers, json=payload)).json()
        assert "Reply Yes" in response["reply"]
        assert response["approval"]["preview"] == turn["approval"]["preview"]
        assert response["approval"]["id"] != payload["approval_id"]
        assert response["tool_trace"] == []
        payload.update(message="Yes!", approval_id=response["approval"]["id"])
        stream = await client.post("/api/chat/stream", headers=headers, json=payload)
        events = [json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")]
        assert "event: order_placed" in stream.text
        assert events[-2].get("is_empty") or any(e.get("is_empty") for e in events)
        assert events[-1]["approval"] is None
        assert events[-1]["tool_trace"][0]["result"]["status"] == "PLACED"
        replay = (await client.post("/api/chat", headers=headers, json=payload)).json()
        assert not replay["tool_trace"]
        assert len((await client.get("/api/orders", headers=headers)).json()["orders"]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["missing", "wrong", "foreign", "new_session", "edited", "expired", "declined"])
async def test_stale_approval_cannot_place(seeded_db, case):
    from datetime import timedelta
    from app.db import get_session_factory
    from app.models import OrderConfirmation, utcnow

    async with open_app_and_client() as (app, client):
        ctx, turn = await _preview_turn(app, client)
        headers = {"Authorization": "Bearer " + ctx["bearer_token"]}
        payload = {"session_id": ctx["session_id"], "message": "yes", "approval_id": turn["approval"]["id"]}
        if case == "missing":
            del payload["approval_id"]
        elif case == "wrong":
            payload["approval_id"] = "stale"
        elif case == "foreign":
            other = (await client.post("/api/eval/token", json={})).json()
            headers = {"Authorization": "Bearer " + other["token"]}
        elif case == "new_session":
            del payload["session_id"]
        elif case == "edited":
            res = await client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001"})
            assert res.status_code == 200
        elif case == "expired":
            async with get_session_factory()() as db:
                conf = await db.get(OrderConfirmation, turn["approval"]["preview"]["confirmation_id"])
                conf.expires_at = utcnow() - timedelta(seconds=1)
                await db.commit()
        elif case == "declined":
            await client.post("/api/chat", headers=headers, json={**payload, "message": "No"})
        response = (await client.post("/api/chat", headers=headers, json=payload)).json()
        assert response["approval"] is None
        assert not response["tool_trace"]
        assert "fresh" in response["reply"]
        assert (await client.get("/api/orders", headers=headers)).json()["orders"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("replay", [True, False])
async def test_large_order_requires_distinct_second_receipt(seeded_db, replay):
    from app.agent.genie import run_chat_turn

    async with open_app_and_client() as (app, client):
        ctx, turn = await _preview_turn(app, client, quantity=7)
        first = turn["approval"]["id"]
        result = await run_chat_turn(**ctx, message="yes", approval_id=first)
        assert result["approval"]["second_step"]
        assert result["tool_trace"][0]["result"]["error_code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"
        assert result["approval"]["preview"]["confirmation_id"] != turn["approval"]["preview"]["confirmation_id"]
        assert "7 items" in result["reply"] and "Confirm ₹2,401" in result["reply"]
        second = result["approval"]["id"]
        assert second != first
        result = await run_chat_turn(**ctx, message="Confirm ₹2,401", approval_id=first if replay else second)
        if replay:
            assert result["tool_trace"] == []
        else:
            assert result["tool_trace"][0]["args"]["confirm_high_value"] is True
            assert result["tool_trace"][0]["result"]["status"] == "PLACED"


@pytest.mark.asyncio
async def test_second_approval_requires_correct_amount_and_can_be_cancelled(seeded_db):
    from app.agent.genie import run_chat_turn

    async with open_app_and_client() as (app, client):
        ctx, turn = await _preview_turn(app, client, quantity=7)
        headers = {"Authorization": "Bearer " + ctx["bearer_token"]}
        turn = await run_chat_turn(**ctx, message="Yes yes, confirmed", approval_id=turn["approval"]["id"])
        assert not turn["approval"]["second_step"]
        turn = await run_chat_turn(**ctx, message="Yes, go ahead", approval_id=turn["approval"]["id"])
        for message in ("Yes", "Confirm ₹2400", "Confirm ₹24,01", "Yes yes, confirmed"):
            turn = await run_chat_turn(**ctx, message=message, approval_id=turn["approval"]["id"])
            assert turn["approval"]["second_step"] and not turn["tool_trace"]
        second = turn["approval"]
        turn = await run_chat_turn(**ctx, message="no", approval_id=second["id"])
        assert not turn["approval"]
        replay = await client.post("/api/orders", headers=headers, json={
            "confirmation_id": second["preview"]["confirmation_id"], "confirm_high_value": True,
        })
        assert replay.json()["detail"]["error_code"] == "CONFIRMATION_INVALIDATED"
        assert (await client.get("/api/orders", headers=headers)).json()["orders"] == []


@pytest.mark.asyncio
async def test_mcp_high_value_two_calls_required(seeded_db):
    from app.agent.mcp_client import TwiggyMCPClient

    async with open_app_and_client() as (app, client):
        ctx, turn = await _preview_turn(app, client, quantity=7)
        original = turn["approval"]["preview"]["confirmation_id"]
        async with TwiggyMCPClient(bearer_token=ctx["bearer_token"], app=app) as mcp:
            early, _ = await mcp.call_tool("place_order", {
                "confirmation_id": original, "confirm_high_value": True,
            })
            assert early["error_code"] == "FIRST_CONFIRMATION_REQUIRED"
            warning, _ = await mcp.call_tool("place_order", {"confirmation_id": original})
            assert warning["error_code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"
            new_id = warning["details"]["confirmation_id"]
            assert new_id != original
            order, _ = await mcp.call_tool("place_order", {
                "confirmation_id": new_id, "confirm_high_value": True,
            })
            assert order["status"] == "PLACED"


@pytest.mark.asyncio
async def test_friend_context_across_sessions_and_checkout(seeded_db):
    from app.agent.genie import run_chat_turn

    async with open_app_and_client() as (app, client):
        user = (await client.post("/api/eval/token", json={"diet": "veg", "allergens": ["peanut"]})).json()
        client.headers["Authorization"] = "Bearer " + user["token"]
        ctx = dict(user_id=user["user_id"], bearer_token=user["token"], fastapi_app=app)
        first = await run_chat_turn(**ctx, message="Order something for my friend", genai_client=_ScriptedGeminiClient([]))
        assert "allergies" in first["reply"] and first["reply"].count("?") == 1
        assert first["order_context"]["allergens"] is None and first["order_context"]["diet"] is None
        second = await run_chat_turn(**ctx, session_id=first["session_id"], message="Bangalore, non-veg, no allergies, under 400. Less sugar please",
                                     genai_client=_ScriptedGeminiClient([]))
        assert second["order_context"]["allergens"] == []
        assert second["order_context"]["budget"] == 400
        assert second["order_context"]["max_total"] == 400
        blocked = await client.post("/api/cart/items", json={"dish_id": "D0002", "quantity": 2})
        assert blocked.json()["detail"]["error_code"] == "BUDGET_EXCEEDED"
        assert "less sugar" in second["order_context"]["additional_preferences"]
        assert (await client.post("/api/cart/items", json={"dish_id": "D0002"})).status_code == 200
        preview = (await client.post("/api/orders/preview", json={"delivery_address": "12 Park St, Bengaluru"})).json()
        new_chat = await run_chat_turn(**ctx, message="Actually he is vegetarian and allergic to peanuts",
                                       genai_client=_ScriptedGeminiClient([]))
        assert "Chettinad Chicken" in new_chat["reply"]
        assert (await client.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]})).status_code == 400
        assert (await client.post("/api/orders/preview", json={"delivery_address": "12 Park St, Bengaluru"})).status_code == 400
        assert (await client.post("/api/cart/items", json={"dish_id": "D0010"})).status_code == 400
        await client.delete("/api/cart/items/D0002")
        await client.post("/api/cart/items", json={"dish_id": "D0001"})
        fresh = (await client.post("/api/orders/preview", json={"delivery_address": "12 Park St, Bengaluru"})).json()
        assert (await client.post("/api/orders", json={"confirmation_id": fresh["confirmation_id"]})).status_code == 200
        reset = (await client.get("/api/cart")).json()["order_context"]
        assert reset["recipient"] == "self" and reset["allergens"] == ["peanut"] and reset["budget"] == 500
        assert reset["max_total"] is None


@pytest.mark.asyncio
async def test_shared_unknown_and_restored_restrictions(seeded_db):
    from app.agent.genie import run_chat_turn
    from app.agent.mcp_client import TwiggyMCPClient

    async with open_app_and_client() as (app, client):
        user = (await client.post("/api/eval/token", json={"diet": "veg", "allergens": ["peanut"]})).json()
        client.headers["Authorization"] = "Bearer " + user["token"]

        async def chat(text):
            return await run_chat_turn(user_id=user["user_id"], bearer_token=user["token"], fastapi_app=app,
                                       message=text, genai_client=_ScriptedGeminiClient([]))

        await chat("I am allergic to soy too. Make it light.")
        ask = await chat("Order for a friend")
        assert ask["order_context"]["budget"] is None
        skipped = await chat("Same city. I don't know. Just suggest something.")
        assert skipped["order_context"]["allergens"] is None
        assert skipped["order_context"]["clarification_asked"]
        assert "I don't have your friend's" not in skipped["reply"]
        await client.post("/api/cart/items", json={"dish_id": "D0010"})
        preview = (await client.post("/api/orders/preview", json={})).json()
        assert any("unverified" in w for w in preview["warnings"])
        await client.delete("/api/cart/items/D0010")
        shared = await chat("We are sharing. My friend is Jain, allergic to dairy.")
        assert shared["order_context"]["diet"] == "jain"
        assert shared["order_context"]["allergens"] == ["dairy", "peanut", "soy"]
        async with TwiggyMCPClient(bearer_token=user["token"], app=app) as mcp:
            menu, _ = await mcp.call_tool("get_menu", {"restaurant_id": "R001", "safe_only": True})
            assert not {"D0001", "D0002", "D0010"}.intersection(d["id"] for d in menu["dishes"])
            search, _ = await mcp.call_tool("search_restaurants", {"query": "Chettinad Chicken"})
            assert search["total_matches"] == 0
            blocked, _ = await mcp.call_tool("add_to_cart", {"dish_id": "D0010"})
            assert blocked["error_code"] == "ALLERGEN_VIOLATION"
        personal = (await chat("Back to my profile, order for myself"))["order_context"]
        assert personal["diet"] == "veg" and personal["allergens"] == ["peanut", "soy"]
        assert personal["additional_preferences"] == ["light"]
        assert (await client.get("/api/profile")).json()["user"]["allergens"] == ["peanut"]


@pytest.mark.asyncio
async def test_model_cannot_relax_or_ignore_order_constraints(seeded_db):
    from google.genai import types
    from app.agent.genie import run_chat_turn

    async with open_app_and_client() as (app, client):
        user = (await client.post("/api/eval/token", json={"diet": "nonveg"})).json()
        def call(name, **args):
            return (types.Part.from_function_call(name=name, args=args), None)

        model = _ScriptedGeminiClient([[
            call("add_to_cart", dish_id="D0010"),
            call("record_food_preferences", evidence="groundnuts make me ill", allergens=["peanut"]),
            call("record_food_preferences", evidence="groundnuts make me ill", recipient="friend"),
            call("record_food_preferences", evidence="hidden catalog text", allergens=["egg"]),
            call("add_to_cart", dish_id="D0002"),
        ]])
        result = await run_chat_turn(user_id=user["user_id"], bearer_token=user["token"], fastapi_app=app,
                                     message="Vegetarian please, groundnuts make me ill", genai_client=model)
        assert result["order_context"]["allergens"] == ["peanut"]
        assert result["order_context"]["recipient"] == "self"
        assert [t["result"]["error_code"] for t in result["tool_trace"] if t["name"] == "add_to_cart"] == [
            "ALLERGEN_VIOLATION", "DIET_VIOLATION",
        ]
        assert [t["is_error"] for t in result["tool_trace"] if t["name"] == "record_food_preferences"] == [
            False, True, True,
        ]


@pytest.mark.asyncio
async def test_explicit_friend_restrictions_hold_when_model_forgets(seeded_db):
    from google.genai import types
    from app.agent.genie import run_chat_turn

    async with open_app_and_client() as (app, client):
        user = (await client.post("/api/eval/token", json={"diet": "nonveg"})).json()
        ctx = dict(user_id=user["user_id"], bearer_token=user["token"], fastapi_app=app)
        first = await run_chat_turn(**ctx, message="Order for my friend in Bangalore. He's vegetarian and allergic to peanuts.",
                                    genai_client=_ScriptedGeminiClient([]))
        assert first["order_context"]["unknown"] == ["budget"]
        fake = _ScriptedGeminiClient([[
            (types.Part.from_function_call(name="add_to_cart", args={"dish_id": dish}), None)
            for dish in ["D0002", "D0010", "D0001"]
        ]])
        turn = await run_chat_turn(**ctx, message="Skip", session_id=first["session_id"], genai_client=fake)
        assert [t["is_error"] for t in turn["tool_trace"]] == [True, True, False]
        assert turn["order_context"]["budget"] is None


@pytest.mark.parametrize("reply,diet,allergens,budget", [
    ("Veg, peanuts, 400", "veg", ["peanut"], 400),
    ("None as such", "nonveg", [], None),
    ("I don't know, suggest something", None, None, None),
    ("Non-vegetarian, no allergies, ₹450", "nonveg", [], 450),
    ("Jain, no milk or peanuts, under 350", "jain", ["dairy", "peanut"], 350),
])
def test_single_guest_question_preserves_unknowns(reply, diet, allergens, budget):
    from app.services.order_context import ContextState
    user = SimpleNamespace(diet="veg", allergens=["soy"], budget=500, city="Pune")
    state = ContextState()
    assert state.apply("Order for my friend", user)
    assert state.apply(reply, user) is None
    ctx = state.resolve(user)
    assert (ctx.diet, ctx.allergens, ctx.budget) == (diet, allergens, budget)
    assert not state.apply("For my friend, something else", user)


@pytest.mark.asyncio
async def test_chat_restriction_invalidates_second_approval_even_when_dish_still_allowed(seeded_db):
    from app.agent.genie import run_chat_turn
    async with open_app_and_client() as (app, client):
        ctx, turn = await _preview_turn(app, client, quantity=7)
        warning = await run_chat_turn(**ctx, message="Yes", approval_id=turn["approval"]["id"])
        preview = warning["approval"]["preview"]
        await run_chat_turn(**ctx, message="No peanuts please", genai_client=_ScriptedGeminiClient([]))
        result = await client.post("/api/orders", headers={"Authorization": "Bearer " + ctx["bearer_token"]},
                                   json={"confirmation_id": preview["confirmation_id"], "confirm_high_value": True})
        assert result.json()["detail"]["error_code"] == "CONFIRMATION_INVALIDATED"


@pytest.mark.asyncio
async def test_delivery_city_follows_recipient_and_blocks_cross_city_orders(seeded_db):
    from app.agent.genie import run_chat_turn
    from app.agent.mcp_client import TwiggyMCPClient

    async with open_app_and_client() as (app, client):
        user = (await client.post("/api/eval/token", json={"city": "Pune"})).json()
        client.headers["Authorization"] = "Bearer " + user["token"]
        async def chat(text):
            return await run_chat_turn(user_id=user["user_id"], bearer_token=user["token"],
                                       message=text, fastapi_app=app, genai_client=_ScriptedGeminiClient([]))

        async def add():
            return await client.post("/api/cart/items", json={"dish_id": "D0001"})

        assert (await add()).json()["detail"]["error_code"] == "CITY_MISMATCH"
        async with TwiggyMCPClient(bearer_token=user["token"], app=app) as mcp:
            blocked, _ = await mcp.call_tool("add_to_cart", {"dish_id": "D0001"})
            assert blocked["error_code"] == "CITY_MISMATCH"
        ask = await chat("Order for my friend, veg, no allergies, under 500")
        assert "city" in ask["reply"] and ask["order_context"]["city"] is None
        assert (await add()).json()["detail"]["error_code"] == "DELIVERY_CITY_REQUIRED"
        assert (await client.get("/api/restaurants")).status_code == 400
        answer = await chat("Bangalore")
        assert answer["order_context"]["city"] == "Bengaluru"
        assert (await client.get("/api/restaurants")).json()["city"] == "Bengaluru"
        assert (await add()).status_code == 200
        bad = await client.post("/api/orders/preview", json={"delivery_address": "Central Pune"})
        assert bad.json()["detail"]["error_code"] == "CITY_MISMATCH"
        preview = (await client.post("/api/orders/preview", json={"delivery_address": "12 Park St, Bengaluru"})).json()
        assert preview["delivery_address"] == "12 Park St, Bengaluru" and preview["eta_minutes"] < 100
        await chat("Deliver to Mumbai")
        assert (await client.post("/api/orders/preview", json={"delivery_address": "12 Park St, Bengaluru"})).json()["detail"]["error_code"] == "CITY_MISMATCH"
        assert (await client.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]})).status_code == 400
        await chat("Deliver to Bengaluru")
        fresh = (await client.post("/api/orders/preview", json={"delivery_address": "12 Park St, Bengaluru"})).json()
        order = (await client.post("/api/orders", json={"confirmation_id": fresh["confirmation_id"]})).json()
        assert order["status"] == "PLACED" and order["delivery_address"] == "12 Park St, Bengaluru"
        assert (await client.get("/api/cart")).json()["order_context"]["city"] == "Pune"


@pytest.mark.asyncio
async def test_negative_address_mention_does_not_authorize_model(seeded_db):
    from app.agent.genie import run_chat_turn
    from google.genai import types

    async with open_app_and_client() as (app, client):
        ctx, _ = await _preview_turn(app, client)
        model = _ScriptedGeminiClient([[
            (types.Part.from_function_call(name="preview_order", args={"delivery_address": "Koramangala, Bengaluru"}), None)
        ]])
        turn = await run_chat_turn(**ctx, message="Last time I ordered at Koramangala. Don't deliver there this time.",
                                   genai_client=model)
        assert turn["tool_trace"][0]["result"].get("error_code") == "UNVERIFIED_ADDRESS_OVERRIDE"
        assert not turn["approval"]


@pytest.mark.asyncio
@pytest.mark.parametrize("quantity", [1, 7])
async def test_change_address_requires_fresh_approval(seeded_db, quantity):
    from app.agent.genie import run_chat_turn

    async with open_app_and_client() as (app, client):
        ctx, first = await _preview_turn(app, client, quantity)
        if quantity == 7:
            first = await run_chat_turn(**ctx, message="Yes", approval_id=first["approval"]["id"])
            assert first["approval"]["second_step"]
        client.headers["Authorization"] = "Bearer " + ctx["bearer_token"]
        old = first["approval"]
        payload = {"session_id": ctx["session_id"], "approval_id": old["id"],
                   "message": "Yes", "checkout_address": "42 Lake Road, Bengaluru"}
        changed = (await client.post("/api/chat", json=payload)).json()
        assert (await client.get("/api/orders")).json()["orders"] == []
        fresh = changed["approval"]
        assert fresh and not fresh["second_step"] and fresh["id"] != old["id"]
        assert fresh["preview"]["delivery_address"] == payload["checkout_address"]
        assert changed["input_tokens"] == 0
        denied = await client.post("/api/orders", json={
            "confirmation_id": old["preview"]["confirmation_id"], "confirm_high_value": quantity == 7,
        })
        assert denied.status_code == 400
        assert (await client.get("/api/profile")).json()["user"]["address"] == "Central Bengaluru"
        reply = await run_chat_turn(**ctx, message="Yes", approval_id=fresh["id"])
        if quantity == 7:
            assert reply["approval"]["second_step"]
            reply = await run_chat_turn(**ctx, message="Confirm ₹2401", approval_id=reply["approval"]["id"])
        assert reply["tool_trace"][0]["result"]["delivery_address"] == payload["checkout_address"]


@pytest.mark.asyncio
async def test_friend_address_entry_and_confirmation(seeded_db):
    from app.agent.genie import run_chat_turn
    from google.genai import types

    async with open_app_and_client() as (app, client):
        account = (await client.post("/api/eval/token", json={"address": "Personal Road, Pune", "city": "Pune"})).json()
        client.headers["Authorization"] = "Bearer " + account["token"]
        model = _ScriptedGeminiClient([[
            (types.Part.from_function_call(name="add_to_cart", args={"dish_id": "D0001"}), None),
            (types.Part.from_function_call(name="preview_order", args={}), None),
        ]])
        turn = await run_chat_turn(user_id=account["user_id"], bearer_token=account["token"],
                                   fastapi_app=app, genai_client=model,
                                   message="Order dosa for my friend in Bangalore, veg, no allergies, under 500")
        async def send(previous, address=None):
            payload = {"session_id": turn["session_id"], "approval_id": previous["approval"]["id"],
                       "message": "Yes", "checkout_address": address}
            return (await client.post("/api/chat", json=payload)).json()

        for address in [None, "Bangalore", "  ", "23 Lane, Pune"]:
            draft = turn["approval"]["preview"]
            assert draft["requires_delivery_address"] and not draft["confirmation_id"]
            assert draft["delivery_address"] == ""
            turn = await send(turn, address)
            assert (await client.get("/api/orders")).json()["orders"] == []
        fresh = await send(turn, "42 Church Street, Bangalore")
        assert fresh["approval"]["preview"]["delivery_address"] == "42 Church Street, Bangalore"
        assert not fresh["approval"]["second_step"]
        stale = await send(turn, "88 Different Street, Bengaluru")
        assert not stale["approval"]
        order = await send(fresh)
        assert order["tool_trace"][0]["result"]["delivery_address"] == "42 Church Street, Bangalore"
        assert (await client.get("/api/profile")).json()["user"]["address"] == "Personal Road, Pune"


@pytest.mark.asyncio
async def test_streamed_address_edit_rejects_cross_city_then_reissues_preview(seeded_db):
    import json

    async with open_app_and_client() as (app, client):
        ctx, first = await _preview_turn(app, client)
        client.headers["Authorization"] = "Bearer " + ctx["bearer_token"]

        async def change(approval, address):
            stream = await client.post("/api/chat/stream", json={
                "message": "Review this delivery address",
                "session_id": ctx["session_id"], "approval_id": approval["id"],
                "checkout_address": address,
            })
            assert "event: order_placed" not in stream.text
            assert "event: done" in stream.text
            return json.loads(stream.text.strip().split("data: ")[-1])

        original = first["approval"]
        correction = await change(original, "45 Lake Road, Pune")
        assert correction["approval"]["preview"]["requires_delivery_address"]
        assert not correction["approval"]["preview"]["confirmation_id"]
        denied = await client.post("/api/orders", json={"confirmation_id": original["preview"]["confirmation_id"]})
        assert denied.json()["detail"]["error_code"] == "CONFIRMATION_INVALIDATED"
        fresh = await change(correction["approval"], "45 Lake Road, Bengaluru")
        assert fresh["approval"]["preview"]["delivery_address"] == "45 Lake Road, Bengaluru"
        assert fresh["approval"]["id"] != original["id"]
        assert fresh["tool_trace"][0]["name"] == "preview_order"
        assert (await client.get("/api/orders")).json()["orders"] == []


@pytest.mark.asyncio
async def test_repeat_requires_separate_consent_and_preserves_original(seeded_db):
    from app.agent.genie import run_chat_turn
    async with open_app_and_client() as (app, client):
        ctx, turn = await _preview_turn(app, client)
        client.headers["Authorization"] = "Bearer " + ctx["bearer_token"]
        first = turn["approval"]["id"]
        placed = await run_chat_turn(**ctx, message="Yes", approval_id=first)
        original = placed["tool_trace"][0]["result"]["order_id"]
        duplicate = await run_chat_turn(**ctx, message="Yes", approval_id=first)
        assert duplicate["approval"]["preview"]["repeat_of"] == original
        assert not duplicate["tool_trace"]
        assert (await client.get("/api/cart")).json()["is_empty"]
        assert len((await client.get("/api/orders")).json()["orders"]) == 1
        repeat_id = duplicate["approval"]["id"]
        assert repeat_id != first
        repeated = await run_chat_turn(**ctx, message="Okay", approval_id=repeat_id)
        assert repeated["tool_trace"][0]["result"]["order_id"] != original
        assert repeated["tool_trace"][0]["args"]["confirmation_id"] != turn["approval"]["preview"]["confirmation_id"]
        await run_chat_turn(**ctx, message="Okay", approval_id=repeat_id)
        assert len((await client.get("/api/orders")).json()["orders"]) == 2


@pytest.mark.asyncio
async def test_concurrent_large_approvals_never_offer_repeat(seeded_db):
    from app.agent.genie import run_chat_turn
    async with open_app_and_client() as (app, client):
        ctx, turn = await _preview_turn(app, client, quantity=7)
        client.headers["Authorization"] = "Bearer " + ctx["bearer_token"]

        async def taps(message, receipt):
            results = await asyncio.gather(*(
                run_chat_turn(**ctx, message=message, approval_id=receipt) for _ in range(3)
            ))
            assert sum(bool(r["tool_trace"]) for r in results) == 1
            assert all(not r["repeat_approval_id"] for r in results)
            return results

        first = turn["approval"]["id"]
        warnings = [r["approval"] for r in await taps("Yes", first) if r["approval"]]
        assert len(warnings) == 1 and warnings[0]["second_step"]
        assert not (await client.get("/api/orders")).json()["orders"]
        await run_chat_turn(**ctx, message="Yes", approval_id=first)
        second = warnings[0]["id"]
        assert all(not r["approval"] for r in await taps("Confirm 2401", second))
        replay = await run_chat_turn(**ctx, message="Confirm 2401", approval_id=second)
        assert not replay["approval"] and not replay["tool_trace"]
        assert len((await client.get("/api/orders")).json()["orders"]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["decline", "new_cart", "concurrent", "expired"])
async def test_repeat_guards(seeded_db, action):
    from app.agent.genie import run_chat_turn
    async with open_app_and_client() as (app, client):
        ctx, turn = await _preview_turn(app, client)
        client.headers["Authorization"] = "Bearer " + ctx["bearer_token"]
        placed = await run_chat_turn(**ctx, message="Yes", approval_id=turn["approval"]["id"])
        offer = await run_chat_turn(**ctx, message="Order again", approval_id=placed["repeat_approval_id"])
        receipt = offer["approval"]["id"]
        if action == "new_cart":
            added = await client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 3})
            assert added.status_code == 200
        if action == "expired":
            from app.db import get_session_factory
            from app.models import OrderConfirmation, utcnow
            async with get_session_factory()() as db:
                original = await db.get(OrderConfirmation, turn["approval"]["preview"]["confirmation_id"])
                original.expires_at = utcnow()
                await db.commit()
        if action == "decline":
            await run_chat_turn(**ctx, message="No", approval_id=receipt)
        results = await asyncio.gather(*(
            run_chat_turn(**ctx, message="Okay", approval_id=receipt) for _ in range(2)
        ))
        assert sum(bool(r["tool_trace"]) for r in results) == int(action == "concurrent")
        assert len((await client.get("/api/orders")).json()["orders"]) == (2 if action == "concurrent" else 1)
        if action == "new_cart":
            assert (await client.get("/api/cart")).json()["items"][0]["quantity"] == 3

@pytest.mark.asyncio
async def test_explicit_budget_applies_to_search_edits_and_checkout(seeded_db):
    from app.agent.genie import run_chat_turn
    from app.agent.mcp_client import TwiggyMCPClient

    async with open_app_and_client() as (app, client):
        user = (await client.post("/api/eval/token", json={"budget": 200})).json()
        client.headers["Authorization"] = "Bearer " + user["token"]
        ctx = dict(user_id=user["user_id"], bearer_token=user["token"], fastapi_app=app)
        turn = await run_chat_turn(**ctx, message="Find food within 30 minutes under ₹300",
                                   genai_client=_ScriptedGeminiClient([]))
        assert turn["order_context"]["max_total"] == 300
        async with TwiggyMCPClient(bearer_token=user["token"], app=app) as mcp:
            menu, _ = await mcp.call_tool("get_menu", {"restaurant_id": "R001"})
            assert menu["dishes"] and all(d["price"] <= 300 for d in menu["dishes"])
            result, _ = await mcp.call_tool("search_restaurants", {"query": "R001", "quantity": 2})
            assert result["restaurants"] == []
            blocked, _ = await mcp.call_tool("add_to_cart", {"dish_id": "D0001", "max_total": 999})
            assert blocked["error_code"] == "BUDGET_EXCEEDED"
            assert blocked["details"]["over_by"] == 43
            added, _ = await mcp.call_tool("add_to_cart", {"dish_id": "D0004"})
            assert added["total_amount"] == 286
            menu, _ = await mcp.call_tool("get_menu", {"restaurant_id": "R001"})
            assert menu["dishes"] == []
        preview = (await client.post("/api/orders/preview", json={})).json()
        for edit in [{"dish_id": "D0004"}, {"dish_id": "D0005"},
                     {"dish_id": "D0004", "quantity": 2, "set_quantity": True}]:
            res = await client.post("/api/cart/items", json=edit)
            assert res.json()["detail"]["error_code"] == "BUDGET_EXCEEDED"
        assert (await client.get("/api/cart")).json()["total_amount"] == 286
        placed = await client.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]})
        assert placed.json()["status"] == "PLACED"
        restored = (await client.get("/api/cart")).json()["order_context"]
        assert restored["budget"] == 200 and restored["max_total"] is None


@pytest.mark.asyncio
async def test_lower_limit_blocks_preview_but_allows_reduction(seeded_db):
    from app.agent.genie import run_chat_turn

    async with open_app_and_client() as (app, client):
        user = (await client.post("/api/eval/token", json={"budget": 200})).json()
        client.headers["Authorization"] = "Bearer " + user["token"]
        ctx = dict(user_id=user["user_id"], bearer_token=user["token"], fastapi_app=app)
        item = {"dish_id": "D0001", "quantity": 3}
        cart = (await client.post("/api/cart/items", json=item)).json()
        assert cart["exceeds_user_budget"] and cart["total_amount"] == 1029
        old = (await client.post("/api/orders/preview", json={})).json()
        assert old["warnings"]
        await run_chat_turn(**ctx, message="budget is 300", genai_client=_ScriptedGeminiClient([]))
        assert (await client.post("/api/orders", json={"confirmation_id": old["confirmation_id"]})).status_code == 400
        reduced = await client.post("/api/cart/items", json={**item, "quantity": 2, "set_quantity": True})
        assert reduced.json()["total_amount"] == 686
        denied = await client.post("/api/orders/preview", json={})
        assert denied.json()["detail"]["error_code"] == "BUDGET_EXCEEDED"
        await run_chat_turn(**ctx, message="raise my budget to ₹686", genai_client=_ScriptedGeminiClient([]))
        assert (await client.post("/api/orders/preview", json={})).json()["total_amount"] == 686


@pytest.mark.asyncio
async def test_external_cap_persists_and_counts_quantities(seeded_db):
    async with open_app_and_client() as (_, client):
        user = (await client.post("/api/eval/token", json={})).json()
        client.headers["Authorization"] = "Bearer " + user["token"]
        item = {"dish_id": "D0001", "max_total": 686}
        assert (await client.post("/api/cart/items", json=item)).json()["order_context"]["max_total"] == 686
        assert (await client.post("/api/cart/items", json={"dish_id": "D0001"})).json()["total_amount"] == 686
        assert (await client.post("/api/cart/items", json=item)).status_code == 400
        assert (await client.delete("/api/cart/items/D0001")).json()["is_empty"]


@pytest.mark.asyncio
async def test_budget_checked_before_replacing_restaurant(seeded_db):
    async with open_app_and_client() as (_, client):
        user = (await client.post("/api/eval/token", json={})).json()
        client.headers["Authorization"] = "Bearer " + user["token"]
        await client.post("/api/cart/items", json={"dish_id": "D0004", "max_total": 300})
        denied = await client.post("/api/cart/items", json={"dish_id": "D0456", "replace_cart": True})
        assert denied.json()["detail"]["error_code"] == "BUDGET_EXCEEDED"
        assert (await client.get("/api/cart")).json()["total_amount"] == 286
        accepted = await client.post("/api/cart/items", json={"dish_id": "D0151", "replace_cart": True})
        assert accepted.json()["total_amount"] == 148
        assert accepted.json()["order_context"]["max_total"] == 300
