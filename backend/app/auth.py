"""Authentication helpers: password hashing, JWT, opaque eval tokens, and FastAPI dependency."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_city_center, get_settings, normalize_city
from .db import get_db
from .guardrails import normalize_allergens, normalize_diet
from .models import AuthToken, User, utcnow


bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt, hex_digest = stored_hash.split("$", 2)
        if scheme != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
        ).hex()
        return hmac.compare_digest(candidate, hex_digest)
    except Exception:
        return False


def create_access_token(user_id: str) -> str:
    settings = get_settings()
    now = utcnow()
    payload = {
        "sub": user_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=settings.jwt_expire_hours)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


async def issue_opaque_token(db: AsyncSession, user_id: str, ttl_hours: int = 72) -> str:
    token = f"twg_{secrets.token_urlsafe(32)}"
    record = AuthToken(
        token=token,
        user_id=user_id,
        expires_at=utcnow() + timedelta(hours=ttl_hours),
    )
    db.add(record)
    await db.flush()
    return token


async def resolve_user_from_token(db: AsyncSession, token: str) -> User | None:
    if not token:
        return None

    # 1. Check DB-backed opaque tokens (used by POST /api/eval/token and MCP clients)
    stmt = select(AuthToken).where(AuthToken.token == token)
    token_row = (await db.execute(stmt)).scalar_one_or_none()
    if token_row is not None:
        if token_row.expires_at is not None:
            exp = token_row.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp <= utcnow():
                return None
        return await db.get(User, token_row.user_id)

    # 2. Fall back to signed JWT (used by web signup/login)
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
        user_id = payload.get("sub")
        if not user_id:
            return None
        return await db.get(User, user_id)
    except jwt.PyJWTError:
        return None


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization Bearer token.",
        )
    user = await resolve_user_from_token(db, credentials.credentials)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Bearer token.",
        )
    return user


async def create_eval_user_with_token(
    db: AsyncSession,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 500,
    address: str | None = None,
    name: str | None = None,
) -> tuple[User, str]:
    canonical_city = normalize_city(city)
    lat, lng = get_city_center(canonical_city)
    uid = str(uuid.uuid4())
    user = User(
        id=uid,
        email=f"eval_{uid[:12]}@twiggy.eval",
        password_hash=hash_password(secrets.token_urlsafe(16)),
        name=name or f"Eval User ({canonical_city})",
        city=canonical_city,
        address=address or f"Central {canonical_city}",
        lat=lat,
        lng=lng,
        diet=normalize_diet(diet),
        allergens=normalize_allergens(allergens),
        budget=max(50, int(budget or 500)),
        is_eval_user=True,
    )
    db.add(user)
    await db.flush()
    token = await issue_opaque_token(db, user.id)
    await db.commit()
    await db.refresh(user)
    return user, token


def serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "city": user.city,
        "address": user.address,
        "lat": user.lat,
        "lng": user.lng,
        "diet": user.diet,
        "allergens": user.allergens or [],
        "budget": user.budget,
        "is_eval_user": user.is_eval_user,
    }
