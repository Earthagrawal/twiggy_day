"""FastAPI routes for Genie Agent streaming chat, chat history, time-of-day suggestions, and Voice STT."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..agent.genie import (
    get_ist_meal_context,
    run_chat_turn,
    stream_chat_turn,
    transcribe_audio_hinglish,
)
from . import responses as api
from ..auth import bearer_scheme, get_current_user
from ..db import get_db
from ..models import ChatSession, User
from ..services import commerce


chat_router = APIRouter(tags=["genie-chat"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None
    approval_id: str | None = None
    checkout_address: str | None = Field(default=None, max_length=255)


@chat_router.post("/api/chat/stream", response_class=StreamingResponse, responses={200: {"content": {"text/event-stream": {}}}})
async def api_chat_stream(
    payload: ChatRequest,
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    user: User = Depends(get_current_user),
) -> StreamingResponse:
    """G1: Stream Genie's response tokens, live MCP tool-call trace, and cart/order updates over SSE."""
    token = credentials.credentials
    user_id = user.id
    fastapi_app = request.app

    async def event_generator():
        try:
            async for ev in stream_chat_turn(
                user_id=user_id,
                bearer_token=token,
                message=payload.message,
                session_id=payload.session_id,
                approval_id=payload.approval_id,
                checkout_address=payload.checkout_address,
                fastapi_app=fastapi_app,
            ):
                event_data = api.CHAT_EVENTS[ev["event"]].model_validate(ev["data"])
                yield f"event: {ev['event']}\ndata: {event_data.model_dump_json(exclude_unset=True)}\n\n"
        except ValidationError:
            error = api.ErrorEvent(error="Invalid event data. Check your cart and orders before retrying.")
            yield f"event: error\ndata: {error.model_dump_json()}\n\n"
        except Exception as exc:
            yield f"event: error\ndata: {api.ErrorEvent(error=str(exc)).model_dump_json()}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@chat_router.post("/api/chat", response_model=api.ChatResponse | api.ChatFailure, response_model_exclude_unset=True)
async def api_chat_sync(
    payload: ChatRequest,
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    user: User = Depends(get_current_user),
) -> dict:
    """Non-streaming chat endpoint used by automated scripts and eval harness."""
    return await run_chat_turn(
        user_id=user.id,
        bearer_token=credentials.credentials,
        message=payload.message,
        session_id=payload.session_id,
        approval_id=payload.approval_id,
        checkout_address=payload.checkout_address,
        fastapi_app=request.app,
    )


@chat_router.get("/api/chat/sessions", response_model=api.Sessions)
async def api_list_sessions(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    stmt = (
        select(ChatSession)
        .where(ChatSession.user_id == user.id)
        .order_by(ChatSession.updated_at.desc())
        .limit(20)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return {
        "ok": True,
        "sessions": [
            {
                "id": s.id,
                "title": s.title,
                "created_at": s.created_at.isoformat(),
                "updated_at": s.updated_at.isoformat(),
            }
            for s in rows
        ],
    }


@chat_router.get("/api/chat/sessions/{session_id}", response_model=api.History)
async def api_get_session(
    session_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    stmt = (
        select(ChatSession)
        .where(ChatSession.id == session_id, ChatSession.user_id == user.id)
        .options(selectinload(ChatSession.messages))
    )
    sess = (await db.execute(stmt)).scalar_one_or_none()
    if sess is None:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    return {
        "ok": True,
        "session": {
            "id": sess.id,
            "title": sess.title,
            "messages": [
                {
                    "id": m.id,
                    "role": m.role,
                    "content": m.content,
                    "tool_trace": m.tool_trace or [],
                    "created_at": m.created_at.isoformat(),
                }
                for m in sess.messages
            ],
        },
    }


@chat_router.get("/api/suggestions", response_model=api.Suggestions, response_model_exclude_unset=True)
async def api_suggestions(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Bonus + G2: Time-of-day IST meal suggestions combined with user's past-order favorites."""
    meal_ctx = get_ist_meal_context()
    prefs = await commerce.get_preference_memory(db, user)
    prompts = list(meal_ctx["quick_prompts"])
    if prefs.get("has_history") and prefs.get("favorite_dishes"):
        fav = prefs["favorite_dishes"][0]
        prompts.insert(0, f"Order my usual {fav['dish_name']} from {fav['restaurant_name']}")
    return {
        "ok": True,
        "meal_context": meal_ctx,
        "preferences": prefs,
        "quick_prompts": prompts[:4],
    }


@chat_router.post("/api/voice/transcribe", response_model=api.Transcript)
async def api_voice_transcribe(
    audio: UploadFile = File(...),
    user: User = Depends(get_current_user),
) -> dict:
    """Bonus: Transcribe English / Hinglish speech via Gemini 2.5 Flash."""
    audio_bytes = await audio.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio upload.")
    if len(audio_bytes) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Audio clip too large (max 10MB).")
    mime = audio.content_type or "audio/webm"
    try:
        transcript = await transcribe_audio_hinglish(audio_bytes, mime_type=mime)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Voice transcription failed: {exc}") from exc
    return {"ok": True, "transcript": transcript}
