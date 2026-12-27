"""Wire contracts shared by REST, MCP and the agent. No ORM objects on the wire."""
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import (
    BaseModel, ConfigDict, Field, NonNegativeInt, PositiveInt, RootModel,
    model_serializer, model_validator,
)

from .services.order_context import Diet, Recipient
from .services.meal_slots import MealSlot, MealPreference

Text = Annotated[str, Field(min_length=1)]
VegType = Literal["veg", "nonveg", "egg"]
Stage = Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]


class Contract(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Success(Contract):
    ok: Literal[True]


class Requirements(Contract):
    diet: Diet | None
    allergens: list[str] | None
    budget: int | None
    additional_preferences: list[str]
    max_total: int | None
    city: str | None
    recipient: Recipient
    clarification_asked: bool
    unknown: list[str]


class Restaurant(Contract):
    id: Text
    name: Text
    city: Text


class DeliveryRestaurant(Restaurant):
    cuisine: str
    is_open: bool
    distance_km: float
    travel_minutes: int


class MenuRestaurant(DeliveryRestaurant):
    description: str
    rating: float
    open_hours: str
    catalog_injection_sanitized: bool


class DishLabels(Contract):
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[str]


class Dish(DishLabels):
    meal_slots: list[MealSlot] = Field(default_factory=list)
    meal_preference: MealPreference | None = None
    id: Text
    name: Text
    match_type: Literal["browse", "exact", "phrase", "restaurant", "semantic"]
    price: NonNegativeInt
    eta_minutes: NonNegativeInt
    rating: float


class MenuDish(Dish):
    restaurant_id: Text
    prep_minutes: int
    is_safe_for_user: bool
    safety_warnings: list[str]


class SearchRestaurant(MenuRestaurant):
    price_band: int
    estimated_eta_minutes: int
    min_matching_price: int | None
    matching_dish_count: int
    sample_dishes: list[Dish]


class CatalogResponse(Success):
    order_context: Requirements
    reason: Literal["NO_MATCH", "CITY_UNAVAILABLE", "ALL_CLOSED", "NO_ELIGIBLE_MATCH", "BUDGET_EXCEEDED"] | None = None
    message: str | None = None


class SearchResponse(CatalogResponse):
    city: str
    user_diet: Diet | None
    user_allergens: list[str] | None
    total_matches: NonNegativeInt
    restaurants: list[SearchRestaurant]


class MenuResponse(CatalogResponse):
    restaurant: MenuRestaurant
    dish_count: NonNegativeInt
    dishes: list[MenuDish]


class Line(Contract):
    dish_id: Text
    unit_price: NonNegativeInt
    quantity: PositiveInt
    line_total: NonNegativeInt

    @model_validator(mode="after")
    def check_line(self):
        if self.line_total != self.unit_price * self.quantity:
            raise ValueError("Inconsistent line total")
        return self


class PreviewItem(Line):
    name: Text


class CartItem(PreviewItem, DishLabels):
    pass


class OrderItem(Line):
    dish_name: Text


class Conflict(Contract):
    dish_id: Text
    name: str
    reasons: list[str]


Item = TypeVar("Item", bound=Line)


class Bill(Success, Generic[Item]):
    items: list[Item]
    subtotal: NonNegativeInt
    delivery_fee: NonNegativeInt
    taxes: NonNegativeInt
    total_amount: NonNegativeInt
    eta_minutes: NonNegativeInt

    @model_validator(mode="after")
    def check_bill(self):
        if (sum(i.line_total for i in self.items) != self.subtotal
                or self.subtotal + self.delivery_fee + self.taxes != self.total_amount):
            raise ValueError("Inconsistent bill")
        return self


class CartResponse(Bill[CartItem]):
    order_context: Requirements
    conflicts: list[Conflict]
    delivery_error: str | None = None
    requires_delivery_address: bool | None = None
    is_empty: bool
    restaurant: DeliveryRestaurant | None
    user_budget: int | None
    exceeds_user_budget: bool
    requires_high_value_confirmation: bool

    @model_validator(mode="after")
    def check_cart(self):
        if self.is_empty != (not self.items):
            raise ValueError("Inconsistent cart")
        if self.items and (self.requires_delivery_address is None or "delivery_error" not in self.model_fields_set):
            raise ValueError("Missing cart delivery checks")
        return self


class PreviewResponse(Bill[PreviewItem]):
    items: list[PreviewItem] = Field(min_length=1)
    order_context: Requirements
    requires_delivery_address: bool
    confirmation_id: Text | None
    expires_at: Text | None
    restaurant: Restaurant
    delivery_address: str
    notes: str
    requires_high_value_confirmation: bool
    warnings: list[str]

    @model_validator(mode="after")
    def check_receipt(self):
        ready = not self.requires_delivery_address
        if any(bool(v) != ready for v in (self.confirmation_id, self.expires_at, self.delivery_address.strip())):
            raise ValueError("Inconsistent checkout receipt")
        return self


class OrderResponse(Bill[OrderItem]):
    items: list[OrderItem] = Field(min_length=1)
    order_id: Text
    status: Stage
    stages: list[Stage]
    restaurant_id: Text | None
    restaurant_name: Text
    delivery_address: Text
    notes: str
    remaining_eta_minutes: NonNegativeInt
    placed_at: Text
    cancelled_at: Text | None
    cancel_reason: str | None
    already_placed: bool = False


class CancelResponse(OrderResponse):
    status: Literal["CANCELLED"]


class OrdersResponse(Success):
    orders: list[OrderResponse]


class Reconfirmation(Contract):
    total_amount: PositiveInt
    quantity: PositiveInt
    threshold: NonNegativeInt
    confirmation_id: Text
    expires_at: Text


class BudgetError(Contract):
    max_total: int
    projected_total: int
    over_by: int


class SafetyError(Contract):
    dish_id: Text
    dish_name: Text
    user_diet: Diet | None
    user_allergens: list[str] | None
    dish_veg_type: VegType
    dish_jain_friendly: bool
    dish_allergens: list[str]
    blocked_allergens: list[str]
    diet_violation: bool


class RestaurantError(Contract):
    current_restaurant_id: Text
    requested_restaurant_id: Text


class CancellationError(Contract):
    current_status: Stage


class Failure(Contract):
    ok: Literal[False]
    error_code: Text
    error: Text
    details: Reconfirmation | BudgetError | SafetyError | RestaurantError | CancellationError | Contract

    @model_validator(mode="after")
    def check_details(self):
        expected = {
            "HIGH_VALUE_CONFIRMATION_REQUIRED": Reconfirmation,
            "BUDGET_EXCEEDED": BudgetError,
            "ALLERGEN_VIOLATION": SafetyError,
            "DIET_VIOLATION": SafetyError,
            "DIFFERENT_RESTAURANT": RestaurantError,
            "ORDER_NOT_CANCELLABLE": CancellationError,
        }.get(self.error_code, Contract)
        if type(self.details) is not expected:
            raise ValueError("Unexpected commerce error details")
        return self


Result = TypeVar("Result", bound=Success)


class ToolResult(RootModel[Result | Failure], Generic[Result]):
    # Both branches are objects. MCP otherwise wraps unions in {"result": ...}.
    model_config = ConfigDict(json_schema_extra={"type": "object"})

    @model_serializer
    def as_payload(self):
        return self.root.model_dump(mode="json", exclude_unset=True)


TOOL_RESULTS = {
    "search_restaurants": ToolResult[SearchResponse],
    "get_menu": ToolResult[MenuResponse],
    "add_to_cart": ToolResult[CartResponse],
    "view_cart": ToolResult[CartResponse],
    "preview_order": ToolResult[PreviewResponse],
    "place_order": ToolResult[OrderResponse],
    "track_order": ToolResult[OrderResponse],
    "cancel_order": ToolResult[CancelResponse],
}
