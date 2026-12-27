"""HTTP-only response bodies and streaming event payloads."""
from typing import Literal

from pydantic import JsonValue

from ..responses import CartResponse, Contract, OrderResponse, PreviewResponse, Requirements, Success


class Health(Contract):
    status: Literal["ok"]
    service: Literal["twiggy-genie"]


class UserProfile(Contract):
    id: str
    email: str
    name: str
    city: str
    address: str
    lat: float
    lng: float
    diet: str
    allergens: list[str]
    budget: int
    is_eval_user: bool


class EvalToken(Contract):
    token: str
    user_id: str
    profile: UserProfile


class Auth(Contract):
    token: str
    user: UserProfile


class Profile(Success):
    user: UserProfile


class Favorite(Contract):
    dish_id: str
    dish_name: str
    restaurant_name: str
    times_ordered: int


class Preferences(Contract):
    has_history: bool
    order_count: int | None = None
    favorite_restaurants: list[str]
    favorite_dishes: list[Favorite]


class PreferencesResponse(Success):
    preferences: Preferences


class MealContext(Contract):
    ist_time: str
    meal_slot: str
    recommended_cuisines: list[str]
    quick_prompts: list[str]


class Suggestions(PreferencesResponse):
    meal_context: MealContext
    quick_prompts: list[str]


class Transcript(Success):
    transcript: str


class ToolCall(Contract):
    id: str
    name: str
    args: dict[str, JsonValue]


class ToolTrace(ToolCall):
    # Includes historical traces, local guardrail decisions and private tools.
    result: dict[str, JsonValue]
    is_error: bool
    latency_ms: int


class Session(Contract):
    id: str
    title: str


class SessionSummary(Session):
    created_at: str
    updated_at: str


class Sessions(Success):
    sessions: list[SessionSummary]


class Message(Contract):
    id: str
    role: str
    content: str
    tool_trace: list[dict[str, JsonValue]]
    created_at: str


class Conversation(Session):
    messages: list[Message]


class History(Success):
    session: Conversation


class ChatPreview(PreviewResponse):
    repeat_of: str | None = None


class Approval(Contract):
    id: str
    preview: ChatPreview
    second_step: bool


class ChatDone(Contract):
    session_id: str
    reply: str
    approval: Approval | None
    repeat_approval_id: str | None
    order_context: Requirements
    tool_calls_count: int
    tool_trace: list[ToolTrace]
    latency_ms: int
    input_tokens: int
    output_tokens: int
    est_cost_usd: float


class ChatResponse(ChatDone, Success):
    pass


class ErrorEvent(Contract):
    error: str


class ChatFailure(ErrorEvent):
    ok: Literal[False]


class SessionEvent(Contract):
    session_id: str
    title: str


class Token(Contract):
    delta: str


CHAT_EVENTS = {
    "session": SessionEvent,
    "token": Token,
    "tool_call": ToolCall,
    "tool_result": ToolTrace,
    "cart_updated": CartResponse,
    "order_placed": OrderResponse,
    "done": ChatDone,
    "error": ErrorEvent,
}
