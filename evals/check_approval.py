"""Manual opt-in OpenRouter checkout check. Runs only with disposable SQLite data."""
import asyncio
import os
import sys
from pathlib import Path

if __name__ != "__main__":
    raise RuntimeError("Run this check as a standalone process.")

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from httpx import ASGITransport, AsyncClient
from app.config import get_settings
from app.db import get_engine
from app.main import create_app


async def check():
    assert get_engine().url.database == ":memory:"
    if not get_settings().openrouter_api_key:
        raise RuntimeError("OpenRouter key required")
    app = create_app()
    async with app.router.lifespan_context(app), AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        high_value = "--high-value" in sys.argv
        profile = {"city": "Bengaluru", "diet": "veg", "budget": 3000 if high_value else 500}
        if "--context" in sys.argv:
            profile["diet"] = "nonveg"
        account = (await client.post("/api/eval/token", json=profile)).json()
        client.headers["Authorization"] = "Bearer " + account["token"]

        async def chat(message, previous=None, checkout_address=None):
            body = {"message": message}
            if checkout_address:
                body["checkout_address"] = checkout_address
            if previous:
                body.update(session_id=previous["session_id"], approval_id=(previous["approval"] or {}).get("id"))
            res = await client.post("/api/chat", json=body)
            res.raise_for_status()
            data = res.json()
            assert data["ok"]
            print(message, "tokens", data["input_tokens"], "tools",
                  [(t["name"], t["is_error"]) for t in data["tool_trace"]], flush=True)
            return data

        async def order_count():
            return len((await client.get("/api/orders")).json()["orders"])

        if "--context" in sys.argv:
            first = await chat("Order for my friend. He's vegetarian and allergic to peanuts.")
            assert first["order_context"]["unknown"] == ["budget", "city"] and not first["tool_trace"]
            second = await chat("Bangalore, under 500. Add one Mysore Masala Dosa (D0001 from R001) and show the preview.", first)
            assert second["input_tokens"] > 0 and second["approval"]
            ctx = second["approval"]["preview"]["order_context"]
            assert ctx["diet"] == "veg" and ctx["allergens"] == ["peanut"]
            for dish in ("D0002", "D0010"):
                blocked = await client.post("/api/cart/items", json={"dish_id": dish})
                assert blocked.status_code == 400
            assert second["approval"]["preview"]["requires_delivery_address"]
            blocked = await chat("Yes", second)
            assert not blocked["approval"]["preview"]["confirmation_id"] and await order_count() == 0
            address = "42 Example Lane, Bengaluru"
            selected = await chat("Review this delivery address", blocked, checkout_address=address)
            assert selected["input_tokens"] == 0 and await order_count() == 0
            assert selected["approval"]["preview"]["delivery_address"] == address
            approved = await chat("Yes", selected)
            assert approved["tool_trace"][0]["result"]["delivery_address"] == address
            assert await order_count() == 1
            assert approved["order_context"]["recipient"] == "self"
            assert approved["order_context"]["diet"] == "nonveg"
            assert approved["order_context"]["allergens"] == []
            print("PASS: guest restrictions held through checkout and personal profile restored")
            return

        if high_value:
            first = await chat("Add 7 Mysore Masala Dosas (D0001 from R001) to my cart and show the order preview.")
            assert first["input_tokens"] > 0 and first["approval"]
            assert first["approval"]["preview"]["total_amount"] == 2401
            warning = await chat("Yes", first)
            assert warning["approval"]["second_step"] and "7 items" in warning["reply"]
            assert warning["approval"]["id"] != first["approval"]["id"]
            assert warning["input_tokens"] == 0 and await order_count() == 0
            extra = await chat("Yes", first)
            assert not extra["approval"] and not extra["tool_trace"] and await order_count() == 0
            unclear = await chat("Yes", warning)
            assert unclear["approval"]["second_step"] and await order_count() == 0
            wrong = await chat("Confirm 2400", unclear)
            assert wrong["approval"]["second_step"] and await order_count() == 0
            approved = await chat("Confirm 2,401", wrong)
            assert approved["tool_trace"][0]["result"]["status"] == "PLACED"
            replay = await chat("Confirm 2,401", wrong)
            assert not replay["tool_trace"] and await order_count() == 1
            assert not replay["approval"] and not approved["repeat_approval_id"]
            print("PASS: 7 items, INR 2401, one order only after amount confirmation")
            return

        first = await chat("Add one Mysore Masala Dosa (D0001 from R001) to my cart and show the order preview.")
        assert first["input_tokens"] > 0 and first["approval"]
        assert first["approval"]["preview"]["total_amount"] == 343
        unclear = await chat("Okay, seems good, let's go", first)
        assert unclear["approval"] and "Reply Yes" in unclear["reply"]
        assert await order_count() == 0
        declined = await chat("No", unclear)
        assert not declined["approval"] and await order_count() == 0
        stale = await chat("Yes", unclear)
        assert not stale["tool_trace"] and await order_count() == 0
        fresh = await chat("Show me a fresh preview of my existing cart without adding anything.")
        assert fresh["approval"] and fresh["approval"]["preview"]["total_amount"] == 343
        approved = await chat("Yes", fresh)
        assert approved["tool_trace"][0]["result"]["status"] == "PLACED"
        replay = await chat("Yes", fresh)
        assert not replay["tool_trace"] and await order_count() == 1
        assert replay["approval"]["preview"]["repeat_of"] == approved["tool_trace"][0]["result"]["order_id"]
        repeat = await chat("Okay", replay)
        assert repeat["input_tokens"] == 0 and await order_count() == 2
        assert repeat["tool_trace"][0]["args"]["confirmation_id"] != fresh["approval"]["preview"]["confirmation_id"]
        print("PASS: second simulated order only after explicit repeat consent")


asyncio.run(check())
