# Time-of-day meal suggestions

## Implemented behavior

Genie interprets each request through the existing search tool. [Meal labels](../backend/app/services/meal_slots.py) cover 46 base names across 3,000 rows. They are curated suggestions. The catalog does not establish nutrition or future availability.

| Request | How search handles it |
| --- | --- |
| A. Breakfast suggestions | An explicit slot filters dishes when no dish, restaurant or cuisine is specified. |
| B. Paneer for lunch | Search for paneer, then prefer lunch matches. Keep off-slot options as alternatives. |
| C. Biryani at 9 AM | A named food alone needs no slot. |
| D. What should I eat now? | `meal_slot=now` prefers the current IST slot. Vague statements without a recommendation request still get a clarifying question. |
| E. Dinner suggestions at 10 AM | The requested slot overrides the clock. Open status still comes from the current catalog. |

`meal_preference=light` or `heavy` ranks matching dishes above unclassified dishes, then opposite labels within the same relevance and slot. If none of the displayed dishes has the requested label, the search message marks them as alternatives. Mildness uses spice filters separately. Checkout, safety and spending limits still apply.

Run `.venv/Scripts/python -m pytest backend/tests/test_meal_slots.py -q` for catalog and API checks. For live checks using disposable accounts and provider quota, run `.venv/Scripts/python evals/check_search.py 3 4 5 6 7 8`. Inspect reply wording as well as tool arguments.

## Original proposal (historical)

## Intention

Make Genie truly time-of-day aware at the **dish level**, not just via prompt hints.

Right now:
- `get_ist_meal_context()` in [`backend/app/agent/genie.py`](../backend/app/agent/genie.py#L75) already computes the current IST clock and 5 meal slots: `Breakfast` (06–11), `Lunch` (11–16), `Evening Snacks` (16–19), `Dinner` (19–23), and `Late Night` (23–06), plus UI quick prompts (`GET /api/suggestions`).
- **The gap:** the LLM only receives `recommended_cuisines` text hints. `search_restaurants` has **no** `meal_slot` parameter or dish-level mapping, so requests like *"breakfast"*, *"lunch"*, *"snacks"*, *"dinner"*, or *"late-night munchies"* cannot actually filter matching dishes.
- **Dataset insight:** [`Dataset/extracted/twiggy_genie_v1/dishes.json`](../Dataset/extracted/twiggy_genie_v1/dishes.json) has 3,000 rows, **but only 46 unique base dish names** (the rest are just variant suffixes like `(Regular)`, `(Large)`, `(Combo)`, `(Special)`, `(Coastal)`).

## Implementation Plan

### 1. Create `backend/app/services/meal_slots.py`
*(Note: an empty 0-byte placeholder may already exist — fill it.)*

- Define canonical `MealSlot` values:
  - `"breakfast"`, `"lunch"`, `"evening_snacks"`, `"dinner"`, `"late_night"`
- Add a single multi-label dictionary `DISH_MEAL_SLOTS` mapping all **46 unique base dish names** to a tuple of valid slots (for example: `"Idli Sambar": ("breakfast", "lunch", "dinner")`, `"Pani Puri": ("evening_snacks",)`).
- Derive the base dish name by stripping the ` (` variant suffix before lookup so all 3,000 rows are covered cleanly without duplicating entries.
- Provide helpers:
  - `base_dish_name(name: str) -> str`
  - `normalize_meal_slot(value: str | None) -> MealSlot | None` — support natural aliases (e.g., `"Evening Snacks"`, `"snack"`, `"afternoon"`, `"night"`, `"munchies"`) and raise `ValueError` on unknown values
  - `get_meal_slots(dish_name: str) -> tuple[MealSlot, ...]`
  - `matches_meal_slot(dish_name: str, slot: MealSlot) -> bool`

### 2. Filter inside `commerce.search_restaurants()`
In [`backend/app/services/commerce.py`](../backend/app/services/commerce.py#L304), accept an optional `meal_slot: str | None = None` parameter and apply filters in this exact order:

1. City scoping, open status, cuisine, min rating
2. Lexical + semantic matching (`search.prepare` / `search.match`)
3. Diet & allergen safety checks (`context.safety(dish)`), spice, ETA, `veg_only`
4. **Optional `meal_slot` filter** — placed **before** `max_price` so `BUDGET_EXCEEDED` only fires for dishes that match the requested slot

Additional requirements in `commerce.py`:
- Raise `CommerceError("INVALID_MEAL_SLOT", ..., 400)` if `normalize_meal_slot()` rejects the input.
- Include `or normalized_slot` in the empty-restaurant skip check so restaurants with zero matching dishes for that slot are omitted.
- Add `meal_slots: list[MealSlot] = Field(default_factory=list)` to `Dish` in [`backend/app/responses.py`](../backend/app/responses.py#L63) and populate it in both `search_restaurants` and `get_menu`.

### 3. Wire the optional `meal_slot` parameter across layers
- **MCP server** ([`backend/app/mcp_server.py`](../backend/app/mcp_server.py#L41)): add optional `meal_slot: MealSlot | None = None` to the `search_restaurants` tool and forward it to `commerce.search_restaurants()`.
- **REST API** ([`backend/app/api/routes.py`](../backend/app/api/routes.py#L215)): add optional `meal_slot: str | None = None` query param to `GET /api/restaurants` and forward it to `commerce.search_restaurants()`.
- **Agent prompt** ([`backend/app/agent/genie.py`](../backend/app/agent/genie.py#L150)): inside `build_system_prompt()`, expose the canonical active IST slot key (`meal_slot="..."`) computed via `normalize_meal_slot(meal_context["meal_slot"])`. Instruct Genie to:
  - Pass `meal_slot` when the user mentions a meal time (*breakfast, lunch, snacks, dinner, late night / munchies*) **or** asks broadly (*"what should I eat right now?"*).
  - Leave `meal_slot` unset when the user requests a specific named dish without a meal-time constraint.

### 4. Tests (`backend/tests/test_meal_slots.py`)
*(Note: an empty 0-byte placeholder may already exist — fill it.)*

- Verify **all 3,000 rows** in `dishes.json` resolve to valid non-empty `meal_slots`.
- Verify `normalize_meal_slot()` alias mapping and `ValueError` / `INVALID_MEAL_SLOT` on invalid inputs.
- Verify `build_system_prompt()` injects the canonical active IST `meal_slot`.
- Verify REST (`GET /api/restaurants`) and MCP `search_restaurants` filter correctly when combining `query`, `city`, allergens/diet, `max_price`, and `meal_slot`.

## Explicitly Out of Scope (Do NOT Do)

- Do **not** create a separate 3,000-row dictionary table in SQLite/Postgres (no DB schema migration).
- Do **not** add new keys to `get_ist_meal_context()`'s return dict (`MealContext` in [`backend/app/api/responses.py`](../backend/app/api/responses.py#L61) uses `extra="forbid"`, which would break `GET /api/suggestions`).
- Do **not** force the clock's `meal_slot` onto explicit named-dish requests (e.g., asking for *Biryani* at 9 AM must still return Biryani unless the user asks for *breakfast*).
- Do **not** weaken or alter existing city, allergen, diet, or budget guardrails.
