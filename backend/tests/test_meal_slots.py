import json
from datetime import datetime
from typing import get_args

import pytest

from test_agent_and_mcp_client import seeded_db, open_app_and_client
from app.config import DEFAULT_DATASET_DIR
from app.services.meal_slots import (
    DISH_MEAL_SLOTS, LIGHT, HEAVY, IST, MealSlot, current_slot, meal_labels,
)


def test_catalog_coverage():
    rows = json.loads((DEFAULT_DATASET_DIR / "dishes.json").read_text(encoding="utf8"))
    assert len(rows) == 3000
    assert {d["name"].partition(" (")[0] for d in rows} == set(DISH_MEAL_SLOTS)
    assert LIGHT.isdisjoint(HEAVY) and LIGHT | HEAVY <= DISH_MEAL_SLOTS.keys()
    for row in rows:
        assert set() < set(meal_labels(row["name"])["meal_slots"]) <= set(get_args(MealSlot))


def test_clock_boundaries():
    from app.agent.genie import get_ist_meal_context
    for hour, expected in [(0, "late_night"), (6, "breakfast"), (11, "lunch"),
                           (16, "evening_snacks"), (19, "dinner"), (23, "late_night")]:
        now = datetime(2026, 1, 1, hour, tzinfo=IST)
        assert current_slot(now) == expected
        assert get_ist_meal_context(now)["meal_slot"].lower().replace(" ", "_") == expected


@pytest.mark.asyncio
async def test_meal_search(seeded_db, monkeypatch):
    from app.agent.mcp_client import TwiggyMCPClient
    async with open_app_and_client() as (app, client):
        account = (await client.post("/api/eval/token", json={
            "city": "Bengaluru", "diet": "veg", "allergens": ["peanut"]
        })).json()
        client.headers["Authorization"] = "Bearer " + account["token"]
        path = "/api/restaurants"
        invalid = await client.get(path, params={"meal_slot": "invalid"})
        assert invalid.status_code == 400 and "INVALID_MEAL_SLOT" in invalid.text
        args = dict(meal_slot="breakfast", max_total=300)
        result = (await client.get(path, params=args)).json()
        async with TwiggyMCPClient(bearer_token=account["token"], app=app) as mcp:
            remote, _ = await mcp.call_tool("search_restaurants", args)
            # MCP wraps untrusted descriptions, REST returns plain text.
            def samples(response):
                return [(r["id"], r["sample_dishes"]) for r in response["restaurants"]]
            assert samples(remote) == samples(result)[:12]
        assert result["restaurants"]
        for r in result["restaurants"]:
            assert r["city"] == "Bengaluru" and r["is_open"]
            for dish in r["sample_dishes"]:
                assert "breakfast" in dish["meal_slots"] and dish["price"] <= 300
                assert dish["veg_type"] == "veg" and "peanut" not in dish["allergens"]

        async def best(**params):
            response = await client.get(path, params=dict(limit=1, **params))
            return response.json()["restaurants"][0]["sample_dishes"][0]

        for preference in ("light", "heavy"):
            top = await best(meal_slot="lunch", meal_preference=preference)
            assert top["meal_preference"] == preference and "lunch" in top["meal_slots"]
        paneer = await best(query="paneer", meal_slot="lunch", match_mode="dish")
        assert "Paneer" in paneer["name"] and "lunch" in paneer["meal_slots"]
        monkeypatch.setattr("app.services.commerce.current_slot", lambda: "breakfast")
        assert "breakfast" in (await best(meal_slot="now"))["meal_slots"]
        assert "dinner" in (await best(meal_slot="dinner"))["meal_slots"]
        named = dict(query="paneer butter masala", match_mode="dish")
        assert await best(**named, meal_slot="breakfast") == await best(**named)
        fallback = (await client.get(path, params={**named, "meal_preference": "light"})).json()
        assert "alternatives only" in fallback["message"]
        assert fallback["restaurants"][0]["sample_dishes"][0]["meal_preference"] == "heavy"
        assert (await client.get("/api/cart")).json()["is_empty"]
