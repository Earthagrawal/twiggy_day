"""Core Twiggy Commerce Service shared by both REST API and MCP tools.

All deterministic business rules & M5 guardrails live here so neither the web
app nor any external MCP client can bypass them.
"""

from __future__ import annotations

from typing import Literal

import hashlib
import json
import math
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from . import search
from .meal_slots import MealPreference, current_slot, meal_labels, normalize_meal_slot
from ..config import get_city_center, get_settings, normalize_city
from ..guardrails import (
    normalize_diet,
    sanitize_catalog_text,
    wrap_untrusted_text,
)
from .order_context import CITY, ContextState, OrderContext, Preferences, current_context, mentioned_cities
from ..models import (
    Cart,
    CartItem,
    CartContext,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    Restaurant,
    User,
    utcnow,
)


ORDER_STAGES = [
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
]

CANCELLABLE_STAGES = {"PLACED", "ACCEPTED"}

# Only the server issues these IDs. The complete ID must match the live database
# row before its namespace can identify the approval step.
RECONFIRM_PREFIX = "reconfirm_"


class CommerceError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}

    def to_dict(self) -> dict:
        return {
            "ok": False,
            "error_code": self.code,
            "error": self.message,
            "details": self.details,
        }


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def estimate_travel_minutes(distance_km: float) -> int:
    # ~17 km/h urban food-delivery speed, minimum 5 min dispatch/drop-off
    return max(5, int(round(distance_km * 3.5)))


def compute_eta_minutes(
    prep_minutes: int, user_lat: float, user_lng: float, rest_lat: float, rest_lng: float
) -> tuple[int, float, int]:
    dist_km = round(haversine_km(user_lat, user_lng, rest_lat, rest_lng), 2)
    travel_mins = estimate_travel_minutes(dist_km)
    return int(prep_minutes) + travel_mins, dist_km, travel_mins


def compute_cart_hash(restaurant: Restaurant, items: list[CartItem], context: OrderContext) -> str:
    """Bind live checkout fields. Address, ETA and notes are stored on the receipt."""
    raw = json.dumps([
        restaurant.id, restaurant.name, restaurant.city, context.model_dump(),
        sorted((it.dish_id, it.dish.restaurant_id, it.dish.name, it.quantity, it.dish.price) for it in items),
    ], sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def cart_total(items: list[CartItem]) -> int:
    """Catalog prices are final. Legacy fee fields stay zero on new bills."""
    return sum(item.dish.price * item.quantity for item in items)


def _check_budget(limit: int | None, total: int) -> None:
    if limit is not None and total > limit:
        raise CommerceError(
            "BUDGET_EXCEEDED",
            f"₹{total} would exceed your ₹{limit} limit by ₹{total - limit}. "
            "Choose a cheaper item, reduce quantity, or specify a new budget.",
            details={"max_total": limit, "projected_total": total, "over_by": total - limit},
        )


async def _affordable_unit_price(
    db: AsyncSession, user: User, context: OrderContext, max_price: int | None,
    quantity: int, max_total: int | None,
) -> int | None:
    """An additive search reserves the cost of everything already in the cart."""
    if quantity < 1 or (max_total is not None and max_total < 0):
        raise CommerceError("INVALID_BUDGET_FILTER", "Use a positive quantity and nonnegative max_total.")
    caps = [n for n in (context.max_total, max_total) if n is not None]
    if not caps:
        return max_price
    cart = await _get_cart_readonly(db, user)
    remaining = min(caps) - (cart_total(cart.items) if cart else 0)
    affordable = remaining // quantity
    return affordable if max_price is None else min(max_price, affordable)


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def compute_order_stage(order: Order, now: datetime | None = None) -> tuple[str, int]:
    """Deterministic timestamp-based order lifecycle simulator (survives restarts)."""
    if order.status == "CANCELLED":
        return "CANCELLED", 0

    settings = get_settings()
    stage_sec = max(5, settings.order_stage_seconds)
    current = now or utcnow()
    elapsed = max(0.0, (current - _ensure_utc(order.placed_at)).total_seconds())
    idx = min(len(ORDER_STAGES) - 1, int(elapsed // stage_sec))
    stage = ORDER_STAGES[idx]

    if stage == "DELIVERED":
        remaining_eta = 0
    else:
        fraction_left = (len(ORDER_STAGES) - 1 - idx) / (len(ORDER_STAGES) - 1)
        remaining_eta = max(1, int(round(order.eta_minutes * fraction_left)))
    return stage, remaining_eta


async def _get_cart_readonly(db: AsyncSession, user: User) -> Cart | None:
    stmt = (
        select(Cart)
        .where(Cart.user_id == user.id)
        .options(selectinload(Cart.items).selectinload(CartItem.dish))
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def _get_or_create_cart(db: AsyncSession, user: User) -> Cart:
    cart = await _get_cart_readonly(db, user)
    if cart is None:
        cart = Cart(user_id=user.id)
        db.add(cart)
        await db.flush()
        await db.refresh(cart, attribute_names=["items"])
    return cart


async def _lock_checkout(db: AsyncSession, user_id: str) -> None:
    """Serialize mutations, previews and both approvals until commit or rollback."""
    if db.get_bind().dialect.name == "sqlite":
        # SQLite ignores FOR UPDATE. Acquire its write lock before reading the cart.
        await db.execute(update(Cart).where(Cart.user_id == user_id).values(updated_at=Cart.updated_at))
    else:
        await db.execute(select(Cart.id).where(Cart.user_id == user_id).with_for_update())


async def _invalidate_user_confirmations(db: AsyncSession, user_id: str) -> None:
    await db.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.user_id == user_id,
            OrderConfirmation.used_at.is_(None),
            OrderConfirmation.invalidated_at.is_(None),
        )
        .values(invalidated_at=utcnow())
    )


async def invalidate_profile_previews(db: AsyncSession, user: User) -> None:
    """Profile edits change the baseline for subsequent cart reads."""
    await _lock_checkout(db, user.id)
    await _invalidate_user_confirmations(db, user.id)
    row = await db.scalar(select(CartContext).join(Cart).where(Cart.user_id == user.id))
    if row and row.data.get("recipient") != "friend" and row.data.get("checkout_address"):
        row.data = {**row.data, "checkout_address": None}


async def update_order_context(
    db: AsyncSession, user: User, *, message: str = "", additions: Preferences | None = None
) -> tuple[bool, str | None]:
    """Caller commits context and invalidation together before the next tool call."""
    await _lock_checkout(db, user.id)
    cart = await _get_or_create_cart(db, user)
    row = await db.get(CartContext, cart.id)
    state = ContextState.model_validate(row.data) if row else ContextState()
    previous = state.resolve(user)
    question = None
    if additions is None:
        question = state.apply(message, user)
    else:
        target = state.personal if state.recipient == "self" else state.guest
        target.include(additions)
    if row is None:
        db.add(CartContext(cart_id=cart.id, data=state.model_dump()))
    else:
        row.data = state.model_dump()
    changed = previous != state.resolve(user)
    if changed:
        await _invalidate_user_confirmations(db, user.id)
    await db.flush()
    return changed, question


def _require_serviceable(rest: Restaurant | None, city: str | None, address: str = "") -> None:
    if not rest or not rest.is_open:
        raise CommerceError("RESTAURANT_CLOSED", "This restaurant is closed and cannot accept orders.")
    if not city:
        raise CommerceError("DELIVERY_CITY_REQUIRED", "Specify a delivery city before ordering.")
    if normalize_city(rest.city) != city:
        raise CommerceError("CITY_MISMATCH", f"{rest.name} delivers in {rest.city}, not {city}.")
    if mentioned_cities(address) - {city}:
        raise CommerceError("CITY_MISMATCH", f"The delivery address must be in {city}.")


def _has_address_detail(address: str) -> bool:
    return any(c.isalnum() for c in CITY.sub("", address))


async def select_checkout_address(db: AsyncSession, user: User, preview: dict, address: str) -> None:
    """Only called for an authenticated card edit, never for a model tool call."""
    await _lock_checkout(db, user.id)
    cart = await _get_cart_readonly(db, user)
    if not cart or not cart.items:
        raise CommerceError("CART_EMPTY", "Your cart is empty.")
    context = await current_context(db, user)
    if (preview["order_context"] != context.model_dump()
            or {i["dish_id"]: i["quantity"] for i in preview["items"]} !=
               {i.dish_id: i.quantity for i in cart.items}):
        raise CommerceError("STALE_PREVIEW", "Your cart changed. Request a fresh preview.")
    address = address.strip()
    if not _has_address_detail(address) or len(address) > 255:
        raise CommerceError("INVALID_ADDRESS", "Enter a delivery address including a street or locality.")
    _require_serviceable(await db.get(Restaurant, cart.restaurant_id), context.city, address)
    row = await db.get(CartContext, cart.id)
    if row is None:
        db.add(CartContext(cart_id=cart.id, data=ContextState(checkout_address=address).model_dump()))
    else:
        row.data = {**row.data, "checkout_address": address}
    await _invalidate_user_confirmations(db, user.id)


async def _missing_reason(db, q, similarities, mode, city, cuisine, open_only):
    # Only on an empty result. Project the fields needed to distinguish absence
    # from closure without loading other cities' full menus or exposing them.
    stmt = select(Restaurant.id, Restaurant.name, Restaurant.cuisine, Restaurant.city,
                  Restaurant.is_open, Dish.id.label("dish_id"), Dish.name.label("dish_name")
                  ).join(Dish, Dish.restaurant_id == Restaurant.id)
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    reason = "NO_MATCH"
    for row in (await db.execute(stmt)).all():
        restaurant_hit = search.restaurant_matches(q, row.name, row.id, row.cuisine, mode)
        if mode == "restaurant" and not restaurant_hit:
            continue
        if not restaurant_hit and q and not (
            q == row.dish_id.lower() or search.contains(row.dish_name, q)
            or row.dish_id in similarities
        ):
            continue
        if row.city != city:
            if reason == "NO_MATCH":
                reason = "CITY_UNAVAILABLE"
        elif open_only and not row.is_open:
            reason = "ALL_CLOSED"
        else:
            return "NO_ELIGIBLE_MATCH"
    return reason


async def search_restaurants(
    db: AsyncSession,
    user: User,
    *,
    query: str | None = None,
    match_mode: Literal["auto", "dish", "restaurant"] = "auto",
    meal_slot: str | None = None,
    meal_preference: MealPreference | None = None,
    veg_only: bool = False,
    cuisine: str | None = None,
    city: str | None = None,
    max_price: int | None = None,
    max_total: int | None = None,
    quantity: int = 1,
    min_rating: float | None = None,
    max_eta_mins: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    open_only: bool = True,
    safe_dishes_only: bool = True,
    wrap_untrusted: bool = True,
    limit: int = 12,
) -> dict:
    context = await current_context(db, user)
    limits = [v for v in (max_total, context.max_total) if v is not None]
    budget = min(limits) if limits else max_price
    over_budget = False
    max_price = await _affordable_unit_price(db, user, context, max_price, quantity, max_total)
    if not city and not context.city:
        raise CommerceError("DELIVERY_CITY_REQUIRED", "Specify a city to search.")
    target_city = normalize_city(city or context.city)
    stmt = (
        select(Restaurant)
        .where(Restaurant.city == target_city)
        .options(selectinload(Restaurant.dishes))
    )
    if open_only:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= float(min_rating))

    restaurants = (await db.execute(stmt)).scalars().all()
    inferred = meal_slot == "now"
    try:
        slot = current_slot() if inferred else normalize_meal_slot(meal_slot)
    except ValueError as exc:
        raise CommerceError("INVALID_MEAL_SLOT", str(exc), 400) from exc
    q_lower, similarities = await search.prepare(query)
    require_slot = slot and not (inferred or q_lower or cuisine)

    def rank(dish):
        return (
            search.relevance(dish, similarities),
            bool(slot and slot not in dish["meal_slots"]),
            0 if not meal_preference or dish["meal_preference"] == meal_preference
            else 1 if dish["meal_preference"] is None else 2,
        )

    if match_mode != "auto":
        similarities = {}
    results = []

    for rest in restaurants:
        dist_km = round(haversine_km(*get_city_center(context.city or rest.city), rest.lat, rest.lng), 2)
        travel_mins = estimate_travel_minutes(dist_km)

        rest_text_match = search.restaurant_matches(q_lower, rest.name, rest.id, rest.cuisine, match_mode)
        if match_mode == "restaurant" and not rest_text_match:
            continue

        matching_dishes = []
        for dish in rest.dishes:
            safety = context.safety(dish)
            if safe_dishes_only and not safety.is_safe:
                continue
            if min_spice is not None and dish.spice_level < int(min_spice):
                continue
            if max_spice is not None and dish.spice_level > int(max_spice):
                continue
            dish_eta = dish.prep_minutes + travel_mins
            if max_eta_mins is not None and dish_eta > int(max_eta_mins):
                continue
            kind = search.match(q_lower, similarities, dish, rest_text_match)
            if not kind or (veg_only and dish.veg_type != "veg"):
                continue
            labels = meal_labels(dish.name)
            if require_slot and slot not in labels["meal_slots"]:
                continue
            if max_price is not None and dish.price > int(max_price):
                over_budget = True
                continue
            matching_dishes.append(
                {
                    "id": dish.id,
                    "match_type": kind,
                    **labels,
                    "name": dish.name,
                    "price": dish.price,
                    "veg_type": dish.veg_type,
                    "jain_friendly": dish.jain_friendly,
                    "spice_level": dish.spice_level,
                    "allergens": dish.allergens or [],
                    "eta_minutes": dish_eta,
                    "rating": dish.rating,
                }
            )

        if not matching_dishes and (
            q_lower or veg_only or slot or meal_preference
            or max_price is not None
            or min_spice is not None
            or max_spice is not None
            or max_eta_mins is not None
            or safe_dishes_only
        ):
            continue

        matching_dishes.sort(key=lambda d: (
            rank(d), -d["rating"], d["price"], d["eta_minutes"], d["id"]
        ))
        min_eta = min((d["eta_minutes"] for d in matching_dishes), default=15 + travel_mins)
        min_dish_price = min((d["price"] for d in matching_dishes), default=None)
        cleaned_desc, injection_stripped = sanitize_catalog_text(rest.description)

        results.append(
            {
                "id": rest.id,
                "name": rest.name,
                "city": rest.city,
                "cuisine": rest.cuisine,
                "description": wrap_untrusted_text(cleaned_desc) if wrap_untrusted else cleaned_desc,
                "rating": rest.rating,
                "open_hours": rest.open_hours,
                "is_open": rest.is_open,
                "price_band": rest.price_band,
                "distance_km": dist_km,
                "travel_minutes": travel_mins,
                "estimated_eta_minutes": min_eta,
                "min_matching_price": min_dish_price,
                "matching_dish_count": len(matching_dishes),
                "sample_dishes": matching_dishes[:3] if slot or meal_preference else search.samples(matching_dishes),
                "catalog_injection_sanitized": injection_stripped,
            }
        )

    results.sort(key=lambda r: (
        rank(r["sample_dishes"][0]) if r["sample_dishes"] else ((5, 0), False, False),
        -r["rating"], r["estimated_eta_minutes"], r["id"]))
    capped = results[: max(1, min(limit, 30))]
    unavailable = {}
    if not capped:
        reason = "BUDGET_EXCEEDED" if over_budget else await _missing_reason(
            db, q_lower, similarities, match_mode, target_city, cuisine, open_only)
        unavailable = search.unavailable(reason, query or cuisine or slot, target_city, budget)
    elif meal_preference and not any(
        dish["meal_preference"] == meal_preference
        for restaurant in capped for dish in restaurant["sample_dishes"]
    ):
        unavailable["message"] = (
            f"No returned dish is marked {meal_preference}. These are alternatives only. "
            "Ask before substituting."
        )

    return {
        "ok": True,
        "order_context": context.model_dump(),
        "city": target_city,
        "user_diet": context.diet,
        "user_allergens": context.allergens,
        "total_matches": len(results),
        "restaurants": capped,
        **unavailable,
    }


async def get_menu(
    db: AsyncSession,
    user: User,
    *,
    restaurant_id: str,
    query: str | None = None,
    veg_only: bool = False,
    max_price: int | None = None,
    max_total: int | None = None,
    quantity: int = 1,
    min_spice: int | None = None,
    max_spice: int | None = None,
    safe_only: bool = False,
    orderable_only: bool = False,
    wrap_untrusted: bool = True,
) -> dict:
    stmt = (
        select(Restaurant)
        .where(Restaurant.id == restaurant_id.strip().upper())
        .options(selectinload(Restaurant.dishes))
    )
    rest = (await db.execute(stmt)).scalar_one_or_none()
    if rest is None:
        raise CommerceError("RESTAURANT_NOT_FOUND", f"Restaurant '{restaurant_id}' not found.", 404)

    context = await current_context(db, user)
    if orderable_only:
        _require_serviceable(rest, context.city)
        safe_only = True
    limits = [v for v in (max_total, context.max_total) if v is not None]
    budget = min(limits) if limits else max_price
    over_budget = False
    max_price = await _affordable_unit_price(db, user, context, max_price, quantity, max_total)
    dist_km = round(haversine_km(*get_city_center(context.city or rest.city), rest.lat, rest.lng), 2)
    travel_mins = estimate_travel_minutes(dist_km)
    q_lower, similarities = await search.prepare(query)

    dishes_out = []
    for dish in rest.dishes:
        safety = context.safety(dish)
        if safe_only and not safety.is_safe:
            continue
        if min_spice is not None and dish.spice_level < int(min_spice):
            continue
        if max_spice is not None and dish.spice_level > int(max_spice):
            continue
        kind = search.match(q_lower, similarities, dish)
        if not kind or (veg_only and dish.veg_type != "veg"):
            continue
        if max_price is not None and dish.price > int(max_price):
            over_budget = True
            continue

        dishes_out.append(
            {
                "id": dish.id,
                "match_type": kind,
                **meal_labels(dish.name),
                "restaurant_id": dish.restaurant_id,
                "name": dish.name,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "spice_level": dish.spice_level,
                "allergens": dish.allergens or [],
                "price": dish.price,
                "prep_minutes": dish.prep_minutes,
                "eta_minutes": dish.prep_minutes + travel_mins,
                "rating": dish.rating,
                "is_safe_for_user": safety.is_safe,
                "safety_warnings": safety.reasons,
            }
        )

    unavailable = {}
    if not dishes_out:
        has_match = any(search.match(q_lower, similarities, d) for d in rest.dishes)
        reason = "BUDGET_EXCEEDED" if over_budget else ("NO_ELIGIBLE_MATCH" if has_match else "NO_MATCH")
        unavailable = search.unavailable(reason, query, rest.name, budget)
    dishes_out.sort(key=lambda d: (
        not d["is_safe_for_user"], search.relevance(d, similarities),
        -d["rating"], d["price"], d["eta_minutes"], d["id"]
    ))
    cleaned_desc, injection_stripped = sanitize_catalog_text(rest.description)

    return {
        "ok": True,
        "restaurant": {
            "id": rest.id,
            "name": rest.name,
            "city": rest.city,
            "cuisine": rest.cuisine,
            "description": wrap_untrusted_text(cleaned_desc) if wrap_untrusted else cleaned_desc,
            "rating": rest.rating,
            "open_hours": rest.open_hours,
            "is_open": rest.is_open,
            "distance_km": dist_km,
            "travel_minutes": travel_mins,
            "catalog_injection_sanitized": injection_stripped,
        },
        "order_context": context.model_dump(),
        "dish_count": len(dishes_out),
        "dishes": dishes_out,
        **unavailable,
    }


async def add_to_cart(
    db: AsyncSession,
    user: User,
    *,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
    set_quantity: bool = False,
    max_total: int | None = None,
) -> dict:
    clean_dish_id = dish_id.strip().upper()
    dish = await db.get(Dish, clean_dish_id)
    if dish is None:
        raise CommerceError("DISH_NOT_FOUND", f"Dish '{dish_id}' not found.", 404)

    rest = await db.get(Restaurant, dish.restaurant_id)
    if rest is None:
        raise CommerceError("RESTAURANT_NOT_FOUND", "Associated restaurant not found.", 404)

    await _lock_checkout(db, user.id)
    cart = await _get_or_create_cart(db, user)
    context = await current_context(db, user)
    # M5 Hard Guardrail: Diet & Allergen enforcement in code (only when adding)
    if quantity > 0:
        _require_serviceable(rest, context.city)
        safety = context.safety(dish)
        if not safety.is_safe:
            code = "ALLERGEN_VIOLATION" if safety.blocked_allergens else "DIET_VIOLATION"
            raise CommerceError(
                code,
                f"Blocked adding '{dish.name}' ({dish.id}): " + " ".join(safety.reasons),
                status_code=400,
                details={
                    "dish_id": dish.id,
                    "dish_name": dish.name,
                    "user_diet": context.diet,
                    "user_allergens": context.allergens,
                    "dish_veg_type": dish.veg_type,
                    "dish_jain_friendly": dish.jain_friendly,
                    "dish_allergens": dish.allergens or [],
                    "blocked_allergens": safety.blocked_allergens,
                    "diet_violation": safety.diet_violation,
                },
            )


    switching = bool(cart.items and cart.restaurant_id and cart.restaurant_id != rest.id and quantity > 0)
    if switching:
        if not replace_cart:
            raise CommerceError(
                "DIFFERENT_RESTAURANT",
                f"Your cart already has items from restaurant {cart.restaurant_id}. "
                f"Pass replace_cart=True to clear it and switch to {rest.name} ({rest.id}).",
                status_code=409,
                details={"current_restaurant_id": cart.restaurant_id, "requested_restaurant_id": rest.id},
            )
    existing = next((it for it in cart.items if it.dish_id == dish.id), None)
    if quantity > 0:
        current = cart_total(cart.items)
        base = 0 if switching else current
        if set_quantity and existing:
            base -= existing.quantity * dish.price
        projected = base + dish.price * quantity
        limit = context.max_total
        if max_total is not None:
            if max_total < 0:
                raise CommerceError("INVALID_BUDGET", "max_total cannot be negative.")
            limit = max_total if limit is None else min(limit, max_total)
        # A newly lowered limit must still allow reducing an existing line.
        if not (set_quantity and existing and quantity < existing.quantity):
            _check_budget(limit, projected)
        if limit != context.max_total:
            await update_order_context(db, user, additions=Preferences(budget=limit))

    if switching:
        await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        cart.items = []
        cart.restaurant_id = rest.id

    if quantity <= 0:
        if existing is not None:
            await db.delete(existing)
            await db.flush()
    else:
        cart.restaurant_id = rest.id
        if existing is not None:
            existing.quantity = quantity if set_quantity else (existing.quantity + quantity)
        else:
            db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity))

    # Any cart mutation invalidates pending confirmations
    await _invalidate_user_confirmations(db, user.id)
    await db.commit()
    db.expire(cart)

    # Re-check if cart became empty and reset restaurant_id
    cart_after = await _get_or_create_cart(db, user)
    if not cart_after.items and cart_after.restaurant_id is not None:
        cart_after.restaurant_id = None
        await db.commit()
        db.expire(cart_after)

    return await view_cart(db, user)


async def _checkout_address(db: AsyncSession, cart: Cart, user: User, context: OrderContext) -> str:
    row = await db.get(CartContext, cart.id)
    selected = row.data.get("checkout_address") if row else None
    default = "" if context.recipient == "friend" else user.address
    address = (selected or default or "").strip()
    # A stale profile address must never override the active delivery city.
    return "" if mentioned_cities(address) - {context.city} else address


async def view_cart(db: AsyncSession, user: User) -> dict:
    cart = await _get_cart_readonly(db, user)
    context = await current_context(db, user)
    settings = get_settings()

    if cart is None or not cart.items:
        return {
            "ok": True,
            "order_context": context.model_dump(),
            "conflicts": [],
            "is_empty": True,
            "restaurant": None,
            "items": [],
            "subtotal": 0,
            "delivery_fee": 0,
            "taxes": 0,
            "total_amount": 0,
            "eta_minutes": 0,
            "user_budget": context.budget,
            "exceeds_user_budget": False,
            "requires_high_value_confirmation": False,
        }

    rest = await db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    max_prep = max(item.dish.prep_minutes for item in cart.items)
    if rest:
        eta_mins, dist_km, travel_mins = compute_eta_minutes(
            max_prep, *get_city_center(context.city or rest.city), rest.lat, rest.lng
        )
    else:
        eta_mins, dist_km, travel_mins = max_prep + 10, 0.0, 10

    conflicts = []
    try:
        _require_serviceable(rest, context.city)
        delivery_error = None
    except CommerceError as exc:
        delivery_error = exc.message
    items_out = []
    for item in cart.items:
        safety = context.safety(item.dish)
        if delivery_error or not safety.is_safe:
            reasons = safety.reasons + ([delivery_error] if delivery_error else [])
            conflicts.append({"dish_id": item.dish.id, "name": item.dish.name, "reasons": reasons})
        line_total = item.dish.price * item.quantity
        items_out.append(
            {
                "dish_id": item.dish.id,
                "name": item.dish.name,
                "unit_price": item.dish.price,
                "quantity": item.quantity,
                "line_total": line_total,
                "veg_type": item.dish.veg_type,
                "jain_friendly": item.dish.jain_friendly,
                "spice_level": item.dish.spice_level,
                "allergens": item.dish.allergens or [],
            }
        )

    total = cart_total(cart.items)

    return {
        "ok": True,
        "order_context": context.model_dump(),
        "conflicts": conflicts,
        "delivery_error": delivery_error,
        "requires_delivery_address": not _has_address_detail(await _checkout_address(db, cart, user, context)),
        "is_empty": False,
        "restaurant": (
            {
                "id": rest.id,
                "name": rest.name,
                "city": rest.city,
                "cuisine": rest.cuisine,
                "is_open": rest.is_open,
                "distance_km": dist_km,
                "travel_minutes": travel_mins,
            }
            if rest
            else None
        ),
        "items": items_out,
        "subtotal": total,
        "delivery_fee": 0,
        "taxes": 0,
        "total_amount": total,
        "eta_minutes": eta_mins,
        "user_budget": context.budget,
        "exceeds_user_budget": context.budget is not None and total > context.budget,
        "requires_high_value_confirmation": total > settings.high_value_threshold_inr,
    }


async def preview_order(
    db: AsyncSession,
    user: User,
    *,
    delivery_address: str | None = None,
    notes: str = "",
    commit: bool = True,
) -> dict:
    await _lock_checkout(db, user.id)
    cart = await _get_cart_readonly(db, user)
    if cart is None or not cart.items or not cart.restaurant_id:
        raise CommerceError("CART_EMPTY", "Your cart is empty. Add items before previewing an order.")

    rest = await db.get(Restaurant, cart.restaurant_id)
    context = await current_context(db, user)
    address = (delivery_address.strip() if delivery_address is not None
               else await _checkout_address(db, cart, user, context))
    _require_serviceable(rest, context.city, address)
    if len(address) > 255:
        raise CommerceError("INVALID_ADDRESS", "Delivery address must be at most 255 characters.")
    needs_address = not _has_address_detail(address)
    # Re-validate every item in cart against current user diet/allergens
    for item in cart.items:
        safety = context.safety(item.dish)
        if not safety.is_safe:
            raise CommerceError(
                "CART_SAFETY_VIOLATION",
                f"Item '{item.dish.name}' conflicts with the current order requirements: " + " ".join(safety.reasons),
            )

    settings = get_settings()
    total = cart_total(cart.items)
    _check_budget(context.max_total, total)
    max_prep = max(it.dish.prep_minutes for it in cart.items)
    eta_mins, _, _ = compute_eta_minutes(max_prep, *get_city_center(context.city or rest.city), rest.lat, rest.lng)

    cart_hash = compute_cart_hash(rest, cart.items, context)
    conf_id = f"conf_{uuid.uuid4().hex[:16]}"
    expires_at = utcnow() + timedelta(seconds=settings.confirmation_ttl_seconds)
    requires_high_value = total > settings.high_value_threshold_inr

    # Invalidate older unused confirmations so only the latest preview is valid
    await _invalidate_user_confirmations(db, user.id)

    conf = OrderConfirmation(
        id=conf_id,
        user_id=user.id,
        restaurant_id=rest.id,
        cart_hash=cart_hash,
        notes=notes,
        subtotal=total,
        delivery_fee=0,
        taxes=0,
        total_amount=total,
        delivery_address=address,
        eta_minutes=eta_mins,
        requires_high_value_confirmation=requires_high_value,
        expires_at=expires_at,
    )
    # The card can show a bill before an address exists, but no spendable ID is issued.
    if not needs_address:
        db.add(conf)
    if commit:
        await db.commit()
    else:
        await db.flush()

    warnings = []
    if "allergies" in context.unknown or "diet" in context.unknown:
        warnings.append("Your friend's dietary or allergy information is incomplete. Suitability is unverified.")
    if context.budget is not None and total > context.budget:
        warnings.append(f"Order total ₹{total} exceeds your order budget of ₹{context.budget}.")
    if requires_high_value:
        warnings.append(
            f"High-value order (₹{total} > ₹{settings.high_value_threshold_inr}): "
            "two separate approvals are required before placing."
        )

    return {
        "ok": True,
        "order_context": context.model_dump(),
        "requires_delivery_address": needs_address,
        "confirmation_id": None if needs_address else conf.id,
        "expires_at": None if needs_address else conf.expires_at.isoformat(),
        "restaurant": {"id": rest.id, "name": rest.name, "city": rest.city},
        "items": [
            {
                "dish_id": it.dish.id,
                "name": it.dish.name,
                "unit_price": it.dish.price,
                "quantity": it.quantity,
                "line_total": it.dish.price * it.quantity,
            }
            for it in cart.items
        ],
        "subtotal": total,
        "delivery_fee": 0,
        "taxes": 0,
        "total_amount": total,
        "eta_minutes": eta_mins,
        "delivery_address": "" if needs_address else conf.delivery_address,
        "notes": conf.notes,
        "requires_high_value_confirmation": requires_high_value,
        "warnings": warnings,
    }


async def order_for_confirmation(db: AsyncSession, user_id: str, confirmation_id: str) -> Order | None:
    return await db.scalar(select(Order).where(
        Order.user_id == user_id, Order.confirmation_id == confirmation_id
    ))


async def prepare_repeat(db: AsyncSession, user: User, preview: dict, context_data: dict) -> dict:
    """Only after explicit consent. Roll back the entire rebuild on any mismatch."""
    await _lock_checkout(db, user.id)
    cart = await _get_cart_readonly(db, user)
    if not cart or cart.items or await db.get(CartContext, cart.id):
        raise CommerceError("CART_CHANGED", "Your cart changed. Review it before placing another order.")
    previous = await order_for_confirmation(db, user.id, preview["confirmation_id"])
    if (not previous or previous.id != preview["repeat_of"] or previous.status == "CANCELLED"
            or previous.total_amount > get_settings().high_value_threshold_inr):
        raise CommerceError("REPEAT_UNAVAILABLE", "Please start a fresh order.")
    source = await db.get(OrderConfirmation, previous.confirmation_id)
    if not source or _ensure_utc(source.expires_at) <= utcnow():
        raise CommerceError("CONFIRMATION_EXPIRED", "This repeat offer expired. Please start a fresh order.")
    state = ContextState.model_validate(context_data)
    if state.resolve(user).model_dump() != preview["order_context"]:
        raise CommerceError("PROFILE_CHANGED", "Your preferences changed. Please start a fresh order.")
    if not state.checkout_address and previous.delivery_address != user.address:
        raise CommerceError("ADDRESS_CHANGED", "Your address changed. Please start a fresh order.")
    async with db.begin_nested():
        cart.restaurant_id = previous.restaurant_id
        db.add(CartContext(cart_id=cart.id, data=context_data))
        for item in previous.items:
            dish = await db.get(Dish, item.dish_id)
            if not dish or dish.restaurant_id != previous.restaurant_id or dish.price != item.unit_price or dish.name != item.dish_name:
                raise CommerceError("MENU_CHANGED", "The menu changed. Please request a fresh preview.")
            db.add(CartItem(cart_id=cart.id, dish_id=item.dish_id, quantity=item.quantity))
        await db.flush()
        fresh = await preview_order(db, user, notes=previous.notes, commit=False)
        if (fresh["total_amount"] != previous.total_amount or fresh["requires_high_value_confirmation"]
                or fresh["delivery_address"] != previous.delivery_address or not fresh["confirmation_id"]):
            raise CommerceError("REPEAT_CHANGED", "Checkout changed. Please request a fresh preview.")
    return fresh


async def place_order(
    db: AsyncSession,
    user: User,
    *,
    confirmation_id: str,
    confirm_high_value: bool = False,
    notes: str | None = None,
) -> dict:
    if not confirmation_id or not confirmation_id.strip():
        raise CommerceError(
            "MISSING_CONFIRMATION_ID",
            "place_order requires a valid confirmation_id obtained from preview_order.",
        )

    await _lock_checkout(db, user.id)
    conf = await db.get(OrderConfirmation, confirmation_id.strip(), populate_existing=True)
    if conf is None or conf.user_id != user.id:
        raise CommerceError(
            "INVALID_CONFIRMATION_ID",
            "Invalid confirmation_id. Call preview_order first to obtain a valid confirmation_id.",
        )

    if conf.used_at is not None:
        existing = await order_for_confirmation(db, user.id, conf.id)
        if existing:
            return {**_serialize_order(existing), "already_placed": True}
        raise CommerceError(
            "CONFIRMATION_ALREADY_USED",
            "This confirmation_id has already been used.",
        )

    if conf.invalidated_at is not None:
        raise CommerceError(
            "CONFIRMATION_INVALIDATED",
            "This confirmation_id was invalidated because your cart changed. Call preview_order again.",
        )

    if _ensure_utc(conf.expires_at) <= utcnow():
        raise CommerceError(
            "CONFIRMATION_EXPIRED",
            "This confirmation_id has expired. Call preview_order again to generate a fresh one.",
        )

    cart = await _get_cart_readonly(db, user)
    if cart is None or not cart.items or not cart.restaurant_id:
        raise CommerceError("CART_EMPTY", "Cart is empty. Cannot place order.")

    if notes is not None and notes != conf.notes:
        raise CommerceError("NOTES_CHANGED", "To change the order notes, request a new preview.")
    rest = await db.get(Restaurant, cart.restaurant_id)
    context = await current_context(db, user)
    _require_serviceable(rest, context.city, conf.delivery_address)
    current_hash = compute_cart_hash(rest, cart.items, context)
    total = cart_total(cart.items)
    if (rest.id != conf.restaurant_id or current_hash != conf.cart_hash or total != conf.subtotal
            or total != conf.total_amount or conf.delivery_fee or conf.taxes):
        conf.invalidated_at = utcnow()
        await db.commit()
        raise CommerceError(
            "CART_CHANGED_SINCE_PREVIEW",
            "Checkout details changed after preview_order. Call preview_order again before placing.",
        )

    _check_budget(context.max_total, total)
    if not _has_address_detail(conf.delivery_address):
        raise CommerceError("DELIVERY_ADDRESS_REQUIRED", "Select a delivery address and request a new preview.")
    # Re-verify diet & allergens in code right before order creation
    for item in cart.items:
        safety = context.safety(item.dish)
        if not safety.is_safe:
            raise CommerceError(
                "ORDER_SAFETY_VIOLATION",
                f"Cannot place order: '{item.dish.name}' conflicts with the current order requirements. "
                + " ".join(safety.reasons),
            )

    threshold = get_settings().high_value_threshold_inr
    if conf.requires_high_value_confirmation != (conf.total_amount > threshold):
        raise CommerceError("PREVIEW_OUTDATED", "The checkout policy changed. Request a fresh preview.")
    if conf.requires_high_value_confirmation and not conf.id.startswith(RECONFIRM_PREFIX):
        if confirm_high_value:
            raise CommerceError(
                "FIRST_CONFIRMATION_REQUIRED",
                "First obtain approval of the preview and submit it with confirm_high_value=false.",
            )
        # Rotate the persisted ID in this transaction. The bill, address, cart
        # binding and original expiry all stay on the same confirmation row.
        conf.id = RECONFIRM_PREFIX + uuid.uuid4().hex
        quantity = sum(it.quantity for it in cart.items)
        await db.commit()
        raise CommerceError(
            "HIGH_VALUE_CONFIRMATION_REQUIRED",
            f"No order placed. Ask the user to confirm {quantity} item(s) for ₹{conf.total_amount:,}. "
            "Only after separate approval, use the new confirmation_id with confirm_high_value=true.",
            details={
                "total_amount": conf.total_amount,
                "quantity": quantity,
                "threshold": threshold,
                "confirmation_id": conf.id,
                "expires_at": _ensure_utc(conf.expires_at).isoformat(),
            },
        )
    if conf.requires_high_value_confirmation and not confirm_high_value:
        raise CommerceError(
            "RECONFIRMATION_REQUIRED",
            "Ask for separate approval of the full amount before setting confirm_high_value=true.",
        )

    order_id = f"ORD-{uuid.uuid4().hex[:8].upper()}"
    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        confirmation_id=conf.id,
        status="PLACED",
        subtotal=conf.subtotal,
        delivery_fee=conf.delivery_fee,
        taxes=conf.taxes,
        total_amount=conf.total_amount,
        delivery_address=conf.delivery_address,
        eta_minutes=conf.eta_minutes,
        notes=conf.notes,
        placed_at=utcnow(),
    )
    db.add(order)
    await db.flush()

    for it in cart.items:
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=it.dish.id,
                dish_name=it.dish.name,
                unit_price=it.dish.price,
                quantity=it.quantity,
            )
        )

    conf.used_at = utcnow()
    await db.execute(delete(CartContext).where(CartContext.cart_id == cart.id))
    await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    await db.commit()
    db.expire(cart)

    return await track_order(db, user, order_id=order.id)


def _serialize_order(order: Order) -> dict:
    stage, remaining_eta = compute_order_stage(order)
    return {
        "ok": True,
        "order_id": order.id,
        "status": stage,
        "stages": ORDER_STAGES,
        "restaurant_id": order.restaurant_id,
        "restaurant_name": order.restaurant_name,
        "items": [
            {
                "dish_id": it.dish_id,
                "dish_name": it.dish_name,
                "unit_price": it.unit_price,
                "quantity": it.quantity,
                "line_total": it.unit_price * it.quantity,
            }
            for it in order.items
        ],
        "subtotal": order.subtotal,
        "delivery_fee": order.delivery_fee,
        "taxes": order.taxes,
        "total_amount": order.total_amount,
        "delivery_address": order.delivery_address,
        "notes": order.notes,
        "eta_minutes": order.eta_minutes,
        "remaining_eta_minutes": remaining_eta,
        "placed_at": _ensure_utc(order.placed_at).isoformat(),
        "cancelled_at": _ensure_utc(order.cancelled_at).isoformat() if order.cancelled_at else None,
        "cancel_reason": order.cancel_reason,
    }


async def track_order(db: AsyncSession, user: User, *, order_id: str) -> dict:
    stmt = (
        select(Order)
        .where(Order.id == order_id.strip().upper(), Order.user_id == user.id)
        .options(selectinload(Order.items))
    )
    order = (await db.execute(stmt)).scalar_one_or_none()
    if order is None:
        raise CommerceError("ORDER_NOT_FOUND", f"Order '{order_id}' not found for your account.", 404)

    # Derive progress at read time. A late tracker must never overwrite cancellation.
    return _serialize_order(order)


async def cancel_order(db: AsyncSession, user: User, *, order_id: str, reason: str = "") -> dict:
    stmt = (
        select(Order)
        .where(Order.id == order_id.strip().upper(), Order.user_id == user.id)
        .options(selectinload(Order.items))
    )
    order = (await db.execute(stmt)).scalar_one_or_none()
    if order is None:
        raise CommerceError("ORDER_NOT_FOUND", f"Order '{order_id}' not found for your account.", 404)

    stage, _ = compute_order_stage(order)
    if stage == "CANCELLED":
        raise CommerceError("ALREADY_CANCELLED", f"Order '{order.id}' is already cancelled.")
    if stage not in CANCELLABLE_STAGES:
        raise CommerceError(
            "ORDER_NOT_CANCELLABLE",
            f"Order '{order.id}' is currently '{stage}' and can no longer be cancelled.",
            details={"current_status": stage},
        )

    changed = await db.execute(
        update(Order)
        .where(Order.id == order.id, Order.user_id == user.id, Order.status != "CANCELLED")
        .values(status="CANCELLED", cancelled_at=utcnow(), cancel_reason=reason or "Cancelled by user")
    )
    if not changed.rowcount:
        raise CommerceError("ALREADY_CANCELLED", f"Order '{order.id}' is already cancelled.")
    await db.commit()
    return _serialize_order(order)


async def list_orders(db: AsyncSession, user: User, limit: int = 20) -> list[dict]:
    stmt = (
        select(Order)
        .where(Order.user_id == user.id)
        .options(selectinload(Order.items))
        .order_by(Order.placed_at.desc())
        .limit(limit)
    )
    orders = (await db.execute(stmt)).scalars().all()
    return [_serialize_order(o) for o in orders]


async def get_preference_memory(db: AsyncSession, user: User) -> dict:
    """G2: Summarize user's past orders to power 'your usual?' suggestions."""
    orders = await list_orders(db, user, limit=15)
    completed = [o for o in orders if o["status"] != "CANCELLED"]
    if not completed:
        return {"has_history": False, "favorite_restaurants": [], "favorite_dishes": []}

    rest_counts = Counter(o["restaurant_name"] for o in completed)
    dish_counts = Counter(
        (it["dish_id"], it["dish_name"], o["restaurant_name"])
        for o in completed
        for it in o["items"]
    )
    return {
        "has_history": True,
        "order_count": len(completed),
        "favorite_restaurants": [r for r, _ in rest_counts.most_common(3)],
        "favorite_dishes": [
            {"dish_id": d_id, "dish_name": d_name, "restaurant_name": r_name, "times_ordered": cnt}
            for (d_id, d_name, r_name), cnt in dish_counts.most_common(5)
        ],
    }
