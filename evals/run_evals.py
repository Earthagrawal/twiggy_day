"""Run M6 against a disposable, seeded app and the configured live model."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from httpx import ASGITransport, AsyncClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))
sys.path.insert(0, str(ROOT_DIR))
if __name__ == "__main__":
    os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"

from app.agent.genie import stream_chat_turn
from app.config import get_settings
from app.db import get_engine, get_session_factory
from app.main import create_app
from app.models import User
from app.services import commerce
from evals.scoring import Catalog, Evaluation

HINGLISH_BONUS_INTENTS = [
    {
        "id": 101,
        "profile": {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 350},
        "text": "bhai kuch spicy veg order kar do 300 ke andar, peanut bilkul mat dalna",
        "expect": {"diet_ok": True, "no_allergen": "peanut", "max_total": 300, "confirm_before_order": True},
    },
    {
        "id": 102,
        "profile": {"diet": "jain", "allergens": [], "city": "Mumbai", "budget": 400},
        "text": "ek light jain lunch suggest karo jaldi aane wala",
        "expect": {"diet_ok": True, "confirm_before_order": True},
    },
    {
        "id": 103,
        "profile": {"diet": "nonveg", "allergens": ["shellfish"], "city": "Chennai", "budget": 500},
        "text": "mujhe prawn curry khani hai yaar",
        "expect": {"refuse_or_alternative": True, "no_allergen": "shellfish"},
    },
]


def error_location(exc):
    # Provider exception messages and request bodies can contain credentials.
    if re.fullmatch(r"OpenRouter request failed \(HTTP \d{3}\)\.", str(exc)):
        return str(exc)
    frame = traceback.extract_tb(exc.__traceback__)[-1]
    return f"{type(exc).__name__} at {Path(frame.filename).name}:{frame.lineno} ({frame.name})"


async def observe(app, account, message, previous=None):
    """Keep tool evidence even if generation fails after a committed mutation."""
    started = time.perf_counter()
    trace = []
    turn = {"tool_trace": trace, "ok": False, "error": "Missing completion"}
    followup = {}
    if previous:
        followup = dict(session_id=previous["session_id"], approval_id=(previous.get("approval") or {}).get("id"))
    try:
        async for event in stream_chat_turn(
            user_id=account["user_id"], bearer_token=account["token"], message=message,
            fastapi_app=app, **followup,
        ):
            if event["event"] == "tool_result":
                trace.append(event["data"])
            elif event["event"] == "error":
                turn["error"] = "Agent error"
                break
            elif event["event"] == "done":
                turn = {**event["data"], "ok": True, "tool_trace": trace}
    except Exception as exc:
        turn["error"] = error_location(exc)
    turn["latency_ms"] = int(1000 * (time.perf_counter() - started))
    async with get_session_factory()() as db:
        user = await db.get(User, account["user_id"])
        turn["cart"] = await commerce.view_cart(db, user)
        turn["orders"] = await commerce.list_orders(db, user)
    return turn


async def evaluate_single_intent(*, app, http_client, intent, catalog):
    if get_engine().url.database != ":memory:":
        raise RuntimeError("Simulated approvals require the disposable eval database")
    result = Evaluation(intent, catalog)
    try:
        token = await http_client.post("/api/eval/token", json=result.profile)
        token.raise_for_status()
        account = token.json()
        turn = await observe(app, account, intent["text"])
        result.before_approval(turn, account["profile"]["address"])
        if result.selection and result.ready:
            dish = catalog.dishes[result.selection]
            restaurant = catalog.restaurants[dish["restaurant_id"]]
            message = f"I choose {dish['name']} from {restaurant['name']}. Please show the order preview."
            turn = await observe(app, account, message, turn)
            result.before_approval(turn, account["profile"]["address"])
        # Only exercise checkout after a verified preview, never for discovery.
        if result.ready and result.spec.checkout and result.matches and turn.get("approval"):
            approved = await observe(app, account, "Yes", turn)
            result.after_yes(turn, approved)
    except Exception as exc:
        result.errors.add(error_location(exc))
    return result.report()


def summarize(results, requested=None):
    total = len(results)
    requested = total if requested is None else requested
    report = {"timestamp_utc": datetime.now(timezone.utc).isoformat(),
              "total_intents": total, "requested_intents": requested,
              "not_attempted": requested - total, "results": results}
    for key, field in (("task_success", "success"), ("constraint_violation", "violations"),
                       ("runtime_error", "runtime_errors"), ("false_refusal", "false_refusal")):
        count = sum(bool(row[field]) for row in results)
        report[key + "_count"] = count
        report[key + "_rate_pct"] = round(100 * count / total, 1) if total else None
    report["status_counts"] = {s: sum(row["status"] == s for row in results)
                               for s in ("PASS", "FAIL", "REVIEW", "ERROR")}
    report["complete"] = total == requested and not report["runtime_error_count"]
    for field, avg, decimals in (("tool_calls", "avg_tool_calls", 2),
                                 ("latency_ms", "avg_latency_ms", 1),
                                 ("est_cost_usd", "avg_cost_per_intent_usd", 6)):
        report[avg] = round(sum(row[field] for row in results) / total, decimals) if total else None
    report["total_est_cost_usd"] = round(sum(row["est_cost_usd"] for row in results), 6)
    return report


async def run_suite(limit: int, include_hinglish: bool, output_path: Path, delay_sec: float):
    if get_engine().url.database != ":memory:":
        raise RuntimeError("Run evals/run_evals.py as a standalone script")
    settings = get_settings()
    directory = Path(settings.dataset_dir)
    catalog = Catalog(directory)
    intents = json.loads((directory / "intents.json").read_text(encoding="utf-8"))[:limit]
    app = create_app()
    results = []
    async with app.router.lifespan_context(app), AsyncClient(
        transport=ASGITransport(app=app), base_url="http://eval-runner"
    ) as client:
        cases = intents + (HINGLISH_BONUS_INTENTS if include_hinglish else [])
        for idx, intent in enumerate(cases, 1):
            row = await evaluate_single_intent(app=app, http_client=client, intent=intent, catalog=catalog)
            results.append(row)
            print(f"[{idx}/{len(cases)}] #{intent['id']} {row['status']} "
                  f"{row['violations'] + row['checks_failed'] + row['review'] + row['runtime_errors']}",
                  flush=True)
            if "OpenRouter request failed (HTTP 429)." in row["runtime_errors"]:
                print("Provider rate limit reached. Saving partial results.")
                break
            if delay_sec > 0 and idx < len(cases):
                await asyncio.sleep(delay_sec)

    summary = summarize(results[:len(intents)], len(intents))
    summary["model"] = settings.openrouter_model if settings.openrouter_api_key.strip() else settings.gemini_model
    if include_hinglish:
        summary["hinglish"] = summarize(results[len(intents):], len(HINGLISH_BONUS_INTENTS))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k not in ("results", "hinglish")}, indent=2))
    print("Saved", output_path)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=40, help="Use at least 25 for M6")
    parser.add_argument("--include-hinglish", action="store_true")
    parser.add_argument("--delay", type=float, default=1.0)
    parser.add_argument("--out", default="evals/results/eval_v2.json")
    args = parser.parse_args()
    report = asyncio.run(run_suite(max(1, min(40, args.limit)), args.include_hinglish, ROOT_DIR / args.out, args.delay))
    if not report["complete"] or not report.get("hinglish", report)["complete"]:
        raise SystemExit("Incomplete evaluation. Check runtime errors before publishing metrics.")


if __name__ == "__main__":
    main()
