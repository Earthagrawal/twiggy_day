"""Idempotent seeder for Twiggy Genie (120 restaurants, 3,000 dishes)."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session_factory, init_db
from app.guardrails import normalize_allergens
from app.models import Dish, Restaurant


async def seed_database(dataset_dir: Path | None = None, force: bool = False) -> tuple[int, int]:
    settings = get_settings()
    base_dir = dataset_dir or Path(settings.dataset_dir)
    rest_path = base_dir / "restaurants.json"
    dish_path = base_dir / "dishes.json"

    if not rest_path.exists() or not dish_path.exists():
        raise FileNotFoundError(
            f"Dataset JSON files not found in {base_dir}. Extract twiggy_genie_v1.zip first."
        )

    await init_db()
    factory = get_session_factory()

    async with factory() as db:
        existing_rests = (await db.execute(select(func.count(Restaurant.id)))).scalar_one()
        existing_dishes = (await db.execute(select(func.count(Dish.id)))).scalar_one()

        if existing_rests >= 120 and existing_dishes >= 3000 and not force:
            return existing_rests, existing_dishes

        restaurants_raw = json.loads(rest_path.read_text(encoding="utf-8"))
        dishes_raw = json.loads(dish_path.read_text(encoding="utf-8"))

        for r in restaurants_raw:
            await db.merge(
                Restaurant(
                    id=r["id"],
                    name=r["name"],
                    city=r["city"],
                    cuisine=r["cuisine"],
                    description=r.get("description", ""),
                    lat=float(r["lat"]),
                    lng=float(r["lng"]),
                    rating=float(r.get("rating", 4.0)),
                    open_hours=r.get("open_hours", "10:00-23:00"),
                    is_open=bool(r.get("is_open", True)),
                    price_band=int(r.get("price_band", 2)),
                )
            )
        await db.flush()

        for d in dishes_raw:
            await db.merge(
                Dish(
                    id=d["id"],
                    restaurant_id=d["restaurant_id"],
                    name=d["name"],
                    veg_type=str(d.get("veg_type", "veg")).lower(),
                    jain_friendly=bool(d.get("jain_friendly", False)),
                    spice_level=int(d.get("spice_level", 2)),
                    allergens=normalize_allergens(d.get("allergens") or []),
                    price=int(d["price"]),
                    prep_minutes=int(d.get("prep_minutes", 15)),
                    rating=float(d.get("rating", 4.0)),
                )
            )

        await db.commit()
        final_rests = (await db.execute(select(func.count(Restaurant.id)))).scalar_one()
        final_dishes = (await db.execute(select(func.count(Dish.id)))).scalar_one()
        return final_rests, final_dishes


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    r_cnt, d_cnt = asyncio.run(seed_database())
    print(f"Seeded Twiggy DB: {r_cnt} restaurants, {d_cnt} dishes.")
