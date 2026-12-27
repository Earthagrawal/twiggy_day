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
    assert get_settings().openrouter_api_key or get_settings().gemini_api_key
    app = create_app()
    cases = [
        ("Bhai kuch meetha khana hai, options dikhao under 300 rupees.", False),
        ("Add one chocolate lava cake to my cart.", False),
        ("Add one Mysore Masala Dosa from R001 to my cart and preview it.", True),
        ("Breakfast ke liye kuch suggest karo.", False),
        ("Lunch ke liye kuch light paneer wala suggest karo.", False),
        ("Suggest a heavy dinner please.", False),
        ("Abhi kya khaun? Suggest something.", False),
        ("Suggest a paneer biryani.", False),
        ("Suggest a light paneer lunch.", False),
    ]
    async with app.router.lifespan_context(app), AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        for i, (message, add) in enumerate(cases):
            if sys.argv[1:] and str(i) not in sys.argv[1:]:
                continue
            account = (await client.post("/api/eval/token", json={
                "city": "Mumbai" if i == 8 else "Bengaluru", "diet": "veg", "budget": 500, "allergens": []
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
            elif i in (1, 7):
                miss = trace[-1]["result"]
                assert miss.get("reason") == ("NO_MATCH" if i == 1 else "CITY_UNAVAILABLE")
                assert result["reply"] == miss["message"]
                if i == 7:
                    assert not trace[-1]["args"].get("meal_slot")
            else:
                assert any(t["name"] == "search_restaurants" and t["result"].get("restaurants") for t in trace)
                if i >= 3:
                    search = next(t for t in trace if t["name"] == "search_restaurants")
                    args = search["args"]
                    assert args.get("meal_slot") == {3: "breakfast", 4: "lunch", 5: "dinner", 6: "now", 8: "lunch"}[i]
                    assert args.get("meal_preference") == {4: "light", 5: "heavy", 8: "light"}.get(i)
                    assert args.get("max_spice") is None
                    assert not args.get("cuisine")
                    if i in (4, 8):
                        assert "paneer" in args["query"].lower()
                        if i == 4:
                            assert "alternatives only" in search["result"]["message"]
                        else:
                            assert search["result"]["restaurants"][0]["sample_dishes"][0]["meal_preference"] == "light"
                            assert "paneer tikka salad" in result["reply"].lower()
                    else:
                        assert not args.get("query")
            print("PASS", i, flush=True)


asyncio.run(check())

