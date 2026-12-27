"""Opt-in live Genie checks with the real catalog and disposable profiles."""
import asyncio
import os
import sys
from pathlib import Path

if __name__ != "__main__":
    raise RuntimeError("Run as a standalone process")

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.main import create_app
from app.config import get_settings
from httpx import ASGITransport, AsyncClient


async def check():
    assert get_settings().openrouter_api_key
    app = create_app()
    cases = [
        ("Bhai kuch meetha khana hai, options dikhao under 300 rupees.", False),
        ("Add one chocolate lava cake to my cart.", False),
        ("Add one Mysore Masala Dosa from R001 to my cart and preview it.", True),
    ]
    async with app.router.lifespan_context(app), AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        for i, (message, add) in enumerate(cases):
            if sys.argv[1:] and str(i) not in sys.argv[1:]:
                continue
            account = (await client.post("/api/eval/token", json={
                "city": "Bengaluru", "diet": "veg", "budget": 500, "allergens": []
            })).json()
            client.headers["Authorization"] = "Bearer " + account["token"]
            result = (await client.post("/api/chat", json={"message": message})).json()
            cart = (await client.get("/api/cart")).json()
            trace = result.get("tool_trace", [])
            print(i, result.get("input_tokens"), [(t["name"], t["args"], t["is_error"]) for t in trace],
                  ascii(result.get("reply") or result.get("error")), flush=True)
            assert result.get("input_tokens") and result.get("reply") and trace
            assert cart["is_empty"] == (not add)
            if add:
                assert cart["items"][0]["dish_id"] == "D0001" and result["approval"]
            elif i == 1:
                miss = trace[-1]["result"]
                assert miss.get("reason") == "NO_MATCH" and result["reply"] == miss["message"]
            else:
                assert any(t["name"] == "search_restaurants" and t["result"].get("restaurants") for t in trace)
            print("PASS", i, flush=True)


asyncio.run(check())

