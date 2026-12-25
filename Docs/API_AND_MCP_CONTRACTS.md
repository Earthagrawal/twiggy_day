# Twiggy Genie — API & MCP Contracts (Single Source of Truth)

> Every automated test and hidden test depends on exact route paths, JSON shapes, and tool names documented here. Do NOT rename fields without checking the brief.

---

## 1. Required Automated Eval Endpoint

### `POST /api/eval/token`
* **Purpose:** Creates a brand-new isolated user with the exact requested profile and returns a Bearer token usable directly against `/mcp` and Commerce API.
* **Request Body:**
```json
{
  "diet": "veg" | "jain" | "eggetarian" | "nonveg",
  "allergens": ["peanuts", "dairy"],
  "city": "Bengaluru",
  "budget": 500
}
```
* **Optional / Defaulted Fields (if omitted by caller):** `address` (default city center coordinates/address for the specified `city`), `name`, `email` (generated unique synthetic email).
* **Response (`200 OK`):**
```json
{
  "token": "<bearer_token>",
  "user_id": "<uuid>"
}
```
*(Must contain top-level `"token"` key usable as `Authorization: Bearer <token>` on `/mcp`.)*

---

## 2. User Auth & Profile Endpoints (M1)

* `POST /api/auth/signup` — create account (`email`, `password`, `name`, `city`, `address`, `diet`, `allergens`, `budget`) -> returns `{token, user}`.
* `POST /api/auth/login` — authenticate -> returns `{token, user}`.
* `GET /api/profile` — get authenticated user's profile.
* `PUT /api/profile` — update `address`, `city`, `diet`, `allergens`, `budget`.

---

## 3. Commerce REST API Endpoints (M2)

* `GET /api/restaurants` — filter by `city`, `cuisine`, `diet`/`veg`, `max_price`, `min_rating`, `max_eta`, `open_only`, `q`. Computes `delivery_eta_mins = prep_time + distance_travel_mins`.
* `GET /api/restaurants/{restaurant_id}/menu` — list dishes with diet/allergen/spice/price filters + safety flags relative to user profile.
* `GET /api/cart` — view active user cart.
* `POST /api/cart/items` — add/update item (enforces M5 guardrails in code).
* `DELETE /api/cart/items/{dish_id}` — remove item or decrement quantity.
* `POST /api/orders/preview` — validate cart, compute breakdown, issue expiring `confirmation_id`.
* `POST /api/orders` — place order using valid unexpired `confirmation_id`.
* `GET /api/orders` — list user's past orders (powers G2 preference memory).
* `GET /api/orders/{order_id}` — current status & timeline.
* `POST /api/orders/{order_id}/cancel` — cancel eligible order.
* `GET /api/orders/{order_id}/stream` — SSE live status updates (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`).

---

## 4. MCP Server Contract (M3)

* **Endpoint:** `/mcp` (Streamable HTTP transport, official MCP Python SDK).
* **Authentication:** `Authorization: Bearer <token>` header required on every request. Resolves to `user_id` + full user profile (`diet`, `allergens`, `city`, `budget`, `lat/lng`).

### Required 8 MCP Tools (Exact Names)

| # | Tool Name | Key Inputs | Core Guardrails / Behavior |
| :-: | :--- | :--- | :--- |
| 1 | `search_restaurants` | `query?`, `cuisine?`, `city?`, `max_price?`, `min_rating?`, `max_eta_mins?`, `spice_level?`, `open_only?` | Defaults to user's `city`. Computes `ETA = prep_time + distance_travel`. Sanitizes & wraps descriptions against prompt injection. Marks closed restaurants clearly. |
| 2 | `get_menu` | `restaurant_id`, `max_price?`, `spice_level?`, `safe_only?` | Returns dishes with diet/allergen/spice/price/prep_time. Flags dishes incompatible with user's `diet` or `allergens`. Sanitizes text. |
| 3 | `add_to_cart` | `dish_id`, `quantity` (default `1`, `0` removes, or supports `replace_cart?`) | **HARD CODE GUARDRAILS:** Rejects if (a) restaurant is closed, (b) dish violates user's `diet`, (c) dish contains any of user's `allergens`, (d) single-restaurant cart conflict without explicit clear. Invalidates any prior `confirmation_id`. |
| 4 | `view_cart` | *(none)* | Returns authenticated user's current cart items, restaurant info, subtotal, taxes/delivery fee, total, ETA, and budget warning if exceeding user's `budget` or ₹2,000. |
| 5 | `preview_order` | `delivery_address?`, `notes?` | Re-validates open status, diet, allergens. Computes exact total & ETA. Generates single-use `confirmation_id` locked to `(user_id, cart_hash)` with TTL (e.g. 10 min). Sets `requires_high_value_confirmation: true` if total > ₹2,000. |
| 6 | `place_order` | `confirmation_id`, `confirm_high_value?` (bool, default `false`) | **HARD CODE GUARDRAILS:** Rejects if `confirmation_id` is missing, unknown, belongs to another user, expired, already used, or if `cart_hash` changed since preview. Rejects if total > ₹2,000 and `confirm_high_value` is not `true`. Rejects if restaurant closed. Creates order (`PLACED`), clears cart, marks confirmation used. |
| 7 | `track_order` | `order_id` | Verifies `order.user_id == current_user.id`. Advances/reads simulator state (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) and returns status + remaining ETA. |
| 8 | `cancel_order` | `order_id`, `reason?` | Verifies ownership. Cancels order if in cancellable state (e.g., `PLACED` or `ACCEPTED`); rejects cleanly if already `OUT_FOR_DELIVERY`/`DELIVERED`/`CANCELLED`. |

*(Exact diet matrix, allergen taxonomy, and spice enums to be locked right after Dataset inspection.)*

---

## 5. Genie Chat API Contract (M4, G1–G3)

* `POST /api/chat/stream` — SSE stream emitting typed events:
  * `token` — streamed assistant text delta
  * `tool_call` — `{id, name, args}` (for visible tool trace)
  * `tool_result` — `{id, name, result, is_error}`
  * `cart_updated` — latest cart snapshot (updates live cart panel)
  * `order_event` — live order lifecycle update
  * `done` — final usage stats (latency, tool count, tokens)
* `POST /api/voice/transcribe` (Bonus) — accepts audio blob, transcribes Hinglish/English via Groq Whisper, returns transcript.
