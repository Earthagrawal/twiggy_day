"""FastAPI REST endpoints for Auth, Eval Token, Profile, Commerce, and Live Order SSE."""

from __future__ import annotations

from typing import Literal

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from . import responses as api
from .. import responses as out
from ..auth import (
    create_access_token,
    create_eval_user_with_token,
    get_current_user,
    hash_password,
    serialize_user,
    verify_password,
)
from ..config import get_city_center, normalize_city
from ..db import get_db, get_session_factory
from ..guardrails import normalize_allergens, normalize_diet
from ..models import User
from ..services import commerce
from ..services.meal_slots import MealPreference
from ..services.commerce import CommerceError


router = APIRouter()


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------


class EvalTokenRequest(BaseModel):
    diet: str = Field(default="veg", description="veg | jain | eggetarian | nonveg")
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru")
    budget: int = Field(default=500, ge=50)
    address: str | None = None
    name: str | None = None


class SignupRequest(BaseModel):
    email: str
    password: str = Field(min_length=4)
    name: str = "Twiggy User"
    city: str = "Bengaluru"
    address: str = "City Center"
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list)
    budget: int = Field(default=500, ge=50)


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdateRequest(BaseModel):
    name: str | None = None
    city: str | None = None
    address: str | None = None
    diet: str | None = None
    allergens: list[str] | None = None
    budget: int | None = Field(default=None, ge=50)


class CartItemRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=0, le=50)
    replace_cart: bool = False
    set_quantity: bool = False
    max_total: int | None = Field(default=None, ge=0)


class PreviewOrderRequest(BaseModel):
    delivery_address: str | None = None
    notes: str = ""


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False
    notes: str | None = None


class CancelOrderRequest(BaseModel):
    reason: str = ""


def _raise_http(err: CommerceError) -> None:
    raise HTTPException(status_code=err.status_code, detail=out.Failure.model_validate(err.to_dict()).model_dump())


# ---------------------------------------------------------------------------
# Health & Required Automated Eval Contract
# ---------------------------------------------------------------------------


@router.get("/health", response_model=api.Health)
async def health() -> dict:
    return {"status": "ok", "service": "twiggy-genie"}


@router.post("/api/eval/token", response_model=api.EvalToken)
async def create_eval_token(
    payload: EvalTokenRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Required contract: creates a fresh isolated user with the requested profile and returns a Bearer token."""
    user, token = await create_eval_user_with_token(
        db,
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        budget=payload.budget,
        address=payload.address,
        name=payload.name,
    )
    return {
        "token": token,
        "user_id": user.id,
        "profile": serialize_user(user),
    }


# ---------------------------------------------------------------------------
# M1: Auth & Profile
# ---------------------------------------------------------------------------


@router.post("/api/auth/signup", response_model=api.Auth)
async def signup(payload: SignupRequest, db: AsyncSession = Depends(get_db)) -> dict:
    email = payload.email.strip().lower()
    existing = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="Email is already registered.")

    city = normalize_city(payload.city)
    lat, lng = get_city_center(city)
    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        name=payload.name.strip() or "Twiggy User",
        city=city,
        address=payload.address.strip() or f"Central {city}",
        lat=lat,
        lng=lng,
        diet=normalize_diet(payload.diet),
        allergens=normalize_allergens(payload.allergens),
        budget=payload.budget,
        is_eval_user=False,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    token = create_access_token(user.id)
    return {"token": token, "user": serialize_user(user)}


@router.post("/api/auth/login", response_model=api.Auth)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> dict:
    email = payload.email.strip().lower()
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    token = create_access_token(user.id)
    return {"token": token, "user": serialize_user(user)}


@router.get("/api/profile", response_model=api.Profile)
async def get_profile(user: User = Depends(get_current_user)) -> dict:
    return {"ok": True, "user": serialize_user(user)}


@router.put("/api/profile", response_model=api.Profile)
async def update_profile(
    payload: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if payload.name is not None:
        user.name = payload.name.strip() or user.name
    if payload.city is not None:
        user.city = normalize_city(payload.city)
        user.lat, user.lng = get_city_center(user.city)
    if payload.address is not None:
        user.address = payload.address.strip() or user.address
    if payload.diet is not None:
        user.diet = normalize_diet(payload.diet)
    if payload.allergens is not None:
        user.allergens = normalize_allergens(payload.allergens)
    if payload.budget is not None:
        user.budget = payload.budget

    if db.is_modified(user, include_collections=False):
        await commerce.invalidate_profile_previews(db, user)
    await db.commit()
    await db.refresh(user)
    return {"ok": True, "user": serialize_user(user)}


# ---------------------------------------------------------------------------
# M2: Commerce API
# ---------------------------------------------------------------------------


@router.get("/api/restaurants", response_model=out.SearchResponse, response_model_exclude_unset=True)
async def api_search_restaurants(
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
    safe_only: bool = True,
    limit: int = Query(default=15, ge=1, le=30),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await commerce.search_restaurants(
            db,
            user,
            query=query,
            match_mode=match_mode,
            meal_slot=meal_slot,
            meal_preference=meal_preference,
            veg_only=veg_only,
            cuisine=cuisine,
            city=city,
            max_price=max_price,
            max_total=max_total,
            quantity=quantity,
            min_rating=min_rating,
            max_eta_mins=max_eta_mins,
            min_spice=min_spice,
            max_spice=max_spice,
            open_only=open_only,
            safe_dishes_only=safe_only,
            wrap_untrusted=False,
            limit=limit,
        )
    except CommerceError as exc:
        _raise_http(exc)


@router.get("/api/restaurants/{restaurant_id}/menu", response_model=out.MenuResponse, response_model_exclude_unset=True)
async def api_get_menu(
    restaurant_id: str,
    query: str | None = None,
    veg_only: bool = False,
    max_price: int | None = None,
    max_total: int | None = None,
    quantity: int = 1,
    min_spice: int | None = None,
    max_spice: int | None = None,
    safe_only: bool = False,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await commerce.get_menu(
            db,
            user,
            restaurant_id=restaurant_id,
            query=query,
            veg_only=veg_only,
            max_price=max_price,
            max_total=max_total,
            quantity=quantity,
            min_spice=min_spice,
            max_spice=max_spice,
            safe_only=safe_only,
            wrap_untrusted=False,
        )
    except CommerceError as exc:
        _raise_http(exc)


@router.get("/api/cart", response_model=out.CartResponse, response_model_exclude_unset=True)
async def api_view_cart(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await commerce.view_cart(db, user)


@router.post("/api/cart/items", response_model=out.CartResponse, response_model_exclude_unset=True)
async def api_add_to_cart(
    payload: CartItemRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await commerce.add_to_cart(
            db,
            user,
            dish_id=payload.dish_id,
            quantity=payload.quantity,
            replace_cart=payload.replace_cart,
            set_quantity=payload.set_quantity,
            max_total=payload.max_total,
        )
    except CommerceError as exc:
        _raise_http(exc)


@router.delete("/api/cart/items/{dish_id}", response_model=out.CartResponse, response_model_exclude_unset=True)
async def api_remove_cart_item(
    dish_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await commerce.add_to_cart(db, user, dish_id=dish_id, quantity=0)
    except CommerceError as exc:
        _raise_http(exc)


@router.post("/api/orders/preview", response_model=out.PreviewResponse, response_model_exclude_unset=True)
async def api_preview_order(
    payload: PreviewOrderRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await commerce.preview_order(
            db, user, delivery_address=payload.delivery_address, notes=payload.notes
        )
    except CommerceError as exc:
        _raise_http(exc)


@router.post("/api/orders", response_model=out.OrderResponse, response_model_exclude_unset=True)
async def api_place_order(
    payload: PlaceOrderRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await commerce.place_order(
            db,
            user,
            confirmation_id=payload.confirmation_id,
            confirm_high_value=payload.confirm_high_value,
            notes=payload.notes,
        )
    except CommerceError as exc:
        _raise_http(exc)


@router.get("/api/orders", response_model=out.OrdersResponse, response_model_exclude_unset=True)
async def api_list_orders(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    orders = await commerce.list_orders(db, user)
    return {"ok": True, "orders": orders}


@router.get("/api/orders/{order_id}", response_model=out.OrderResponse, response_model_exclude_unset=True)
async def api_track_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await commerce.track_order(db, user, order_id=order_id)
    except CommerceError as exc:
        _raise_http(exc)


@router.post("/api/orders/{order_id}/cancel", response_model=out.CancelResponse, response_model_exclude_unset=True)
async def api_cancel_order(
    order_id: str,
    payload: CancelOrderRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await commerce.cancel_order(db, user, order_id=order_id, reason=payload.reason)
    except CommerceError as exc:
        _raise_http(exc)


@router.get("/api/orders/{order_id}/stream", response_class=StreamingResponse, responses={200: {"content": {"text/event-stream": {}}}})
async def api_stream_order_status(
    order_id: str,
    user: User = Depends(get_current_user),
) -> StreamingResponse:
    """G3: Server-Sent Events stream pushing live order status updates."""
    factory = get_session_factory()
    async with factory() as session:
        try:
            initial = await commerce.track_order(session, user, order_id=order_id)
        except CommerceError as exc:
            _raise_http(exc)

    async def event_generator():
        last_status = initial["status"]
        yield f"event: status\ndata: {out.OrderResponse.model_validate(initial).model_dump_json(exclude_unset=True)}\n\n"
        for _ in range(120):
            if last_status in {"DELIVERED", "CANCELLED"}:
                return
            await asyncio.sleep(2.0)
            async with factory() as session:
                try:
                    snapshot = await commerce.track_order(session, user, order_id=order_id)
                except CommerceError as exc:
                    yield f"event: error\ndata: {out.Failure.model_validate(exc.to_dict()).model_dump_json()}\n\n"
                    return
            if snapshot["status"] != last_status:
                last_status = snapshot["status"]
                yield f"event: status\ndata: {out.OrderResponse.model_validate(snapshot).model_dump_json(exclude_unset=True)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/api/preferences", response_model=api.PreferencesResponse, response_model_exclude_unset=True)
async def api_preferences(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    prefs = await commerce.get_preference_memory(db, user)
    return {"ok": True, "preferences": prefs}
