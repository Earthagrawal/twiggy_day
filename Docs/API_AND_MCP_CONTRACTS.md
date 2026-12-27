# Twiggy Genie — API & MCP Contracts (Single Source of Truth)

> Every automated test and hidden test depends on exact route paths, JSON shapes, and tool names documented here. Verified against implemented code in `backend/app/api/`, `backend/app/mcp_server.py`, and `backend/app/agent/genie.py`.

---

## Deployment and session recovery

Set `APP_ENV=production` explicitly on the host. Configure `JWT_SECRET` with a private random signing key in the host's secret settings. Supply `CORS_ORIGINS` as comma-separated browser origins (scheme, hostname and optional port, without paths or trailing slashes). Include the deployed web app and any browser-based grader that needs access. Server-to-server MCP clients can continue using bearer tokens. Production settings reject blank or default secrets and missing or wildcard origins. Local defaults remain unchanged.

The browser keeps the saved identity on temporary failures and offers Retry. An authentication rejection requires an explicit login or new profile. Signing out clears this browser's session across tabs. A token copied to an external client remains valid until its expiry. Reconnection reads cart and orders again without repeating the last purchase.

Tracking derives progress from placement time. One stage takes `ORDER_STAGE_SECONDS` (15 seconds by default, minimum 5). The displayed ETA is a separate estimate in minutes. Cancellation is final and allowed only during PLACED or ACCEPTED. A missing or other user's order returns HTTP 404 before the tracking stream opens.

For local regressions, run `.venv/Scripts/python -m pytest -q` from the project root. From `frontend`, run `npm run build` and then `node tests/recovery.cjs` with Chrome installed and `playwright-core` available to Node (for example via `npm install --no-save --package-lock=false playwright-core`). This browser test intercepts API requests and loads the built page without a running server.

## 1. Required Automated Eval Endpoint

### `POST /api/eval/token`
* **Purpose:** Creates a brand-new isolated user with the exact requested profile and returns a Bearer token usable directly against `/mcp` and Commerce API.
* **Request Body:**
```json
{
  "diet": "veg",
  "allergens": ["peanuts", "dairy"],
  "city": "Bengaluru",
  "budget": 500
}
```
* **Optional / Defaulted Fields:** `address` (defaults to city center), `name` (auto-generated).
* **Response (`200 OK`):**
```json
{
  "token": "<bearer_token>",
  "user_id": "<uuid>",
  "profile": { "...": "..." }
}
```

---

## 2. User Auth & Profile Endpoints (M1)

* `GET /health` — health check (`{"status": "ok", "service": "twiggy-genie"}`).
* `POST /api/auth/signup` — create account (`email`, `password`, `name`, `city`, `address`, `diet`, `allergens`, `budget`) -> returns `{token, user}`.
* `POST /api/auth/login` — authenticate (`email`, `password`) -> returns `{token, user}`.
* `GET /api/profile` — get authenticated user's profile (`{ok, user}`).
* `PUT /api/profile` — update `name`, `city`, `address`, `diet`, `allergens`, `budget`.

---

## 3. Commerce REST API Endpoints (M2)

* `GET /api/restaurants` — filter by `query`, `veg_only`, `cuisine`, `city`, `max_price`, `min_rating`, `max_eta_mins`, `min_spice`, `max_spice`, `open_only`, `safe_only`, `limit`. Computes `eta_minutes = prep_minutes + travel_minutes`.
* `GET /api/restaurants/{restaurant_id}/menu` — list dishes with `query`, `veg_only`, `max_price`, `min_spice`, `max_spice`, `safe_only` + per-user safety flags (`is_safe_for_user`, `safety_warnings`).
* `GET /api/cart` — view active user cart with item total, ETA, and budget flags.
* `POST /api/cart/items` — add/update item (`dish_id`, `quantity`, `replace_cart`, `set_quantity`); enforces M5 guardrails in code.
* `DELETE /api/cart/items/{dish_id}` — remove item from cart (sets quantity to `0`).
* `POST /api/orders/preview` — validate cart, compute breakdown, issue expiring `confirmation_id` (`delivery_address?`, `notes?`).
* `POST /api/orders` — place order (`confirmation_id`, `confirm_high_value?`, `notes?`).
* `GET /api/orders` — list user's past orders (powers G2 preference memory).
* `GET /api/orders/{order_id}` — current status & timeline.
* `POST /api/orders/{order_id}/cancel` — cancel eligible order (`PLACED` or `ACCEPTED` only).
* `GET /api/orders/{order_id}/stream` — SSE live status updates (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`).
* `GET /api/preferences` — G2 preference summary from user's non-cancelled past orders.

---

## 4. MCP Server Contract (M3)

* **Endpoint:** `/mcp` (Streamable HTTP transport, official MCP Python SDK v2, stateless JSON-RPC, in-place path rewrite avoiding `307` redirects).
* **Authentication:** `Authorization: Bearer <token>` header required on every request (`401` if missing/invalid). Resolves to `user_id` + full user profile (`diet`, `allergens`, `city`, `budget`, `lat/lng`).

### Response validation

All eight tools publish input and output schemas through `tools/list`. Each commerce result is available as both `structuredContent` and the same JSON object in one text block. A business rejection returns `{ok: false, error_code, error, details}`. A protocol error always takes precedence. Genie rejects missing, conflicting or invalid results and asks the user to check state before retrying.

[Commerce models](../backend/app/responses.py) validate the REST and MCP payloads, including individual lines and totals. [HTTP models](../backend/app/api/responses.py) cover account, history, chat, suggestions and voice responses. See `/openapi.json` for JSON response schemas. Streams validate each event before sending.

### Checkout binding

Set notes at preview. Omit them at placement or send the identical text. A conflicting value, including clearing a nonempty note, returns `NOTES_CHANGED`. Only a new preview can authorize different instructions. The original confirmation remains valid for the unchanged order until expired, invalidated or used. A retry of a completed placement returns the original order.

Checkout binds restaurant and dish identities and names, quantities, prices and order requirements. The confirmation stores the bill, destination, ETA and notes across both approval steps. Startup adds the notes column to existing databases. Outstanding previews created before this change need a fresh preview because their cart fingerprints use the old format.

### Required 8 MCP Tools (Exact Names & Implemented Signatures)

| # | Tool Name | Key Inputs | Core Guardrails / Behavior |
| :-: | :--- | :--- | :--- |
| 1 | `search_restaurants` | `query?`, `veg_only=False`, `cuisine?`, `city?`, `max_price?`, `min_rating?`, `max_eta_mins?`, `min_spice?`, `max_spice?`, `open_only=True` | Defaults to user's `city`. Computes `ETA = prep_minutes + travel_minutes`. Filters safe dishes only. Sanitizes & wraps descriptions in `<untrusted_catalog_text>`. |
| 2 | `get_menu` | `restaurant_id`, `query?`, `veg_only=False`, `max_price?`, `min_spice?`, `max_spice?`, `safe_only=False` | Returns dishes with `veg_type`, `jain_friendly`, `spice_level`, `allergens`, `price`, `eta_minutes`, and `is_safe_for_user` + `safety_warnings`. Sanitizes & wraps restaurant description. |
| 3 | `add_to_cart` | `dish_id`, `quantity=1`, `replace_cart=False`, `set_quantity=False` | **HARD CODE GUARDRAILS:** Rejects closed restaurants (`RESTAURANT_CLOSED`), diet violations (`DIET_VIOLATION`), allergen violations (`ALLERGEN_VIOLATION`), and cross-restaurant cart conflicts (`DIFFERENT_RESTAURANT`). Invalidates pending confirmations. |
| 4 | `view_cart` | *(none)* | Read-only snapshot of authenticated user's cart, restaurant, item total, ETA, `exceeds_user_budget`, and `requires_high_value_confirmation`. |
| 5 | `preview_order` | `delivery_address?`, `notes=""` | Re-validates open status, diet, and allergens. Once an address is available, generates single-use `confirmation_id` locked to `(user_id, cart_hash)` with 10-min TTL. Sets `requires_high_value_confirmation: true` if total > ₹2,000. |
| 6 | `place_order` | `confirmation_id`, `confirm_high_value=False`, `notes=None` | Checks owner, expiry, cart, prices and bill. Above ₹2,000, follow the two steps below. Only final success returns an order ID and clears the cart. |
| 7 | `track_order` | `order_id` | Verifies `order.user_id == current_user.id`. Computes deterministic timestamp-based stage (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) and remaining ETA. |
| 8 | `cancel_order` | `order_id`, `reason=""` | Verifies ownership. Cancels order only in `PLACED` or `ACCEPTED`; rejects cleanly (`ORDER_NOT_CANCELLABLE` / `ALREADY_CANCELLED`) otherwise. |

*(Diet enum: `veg`, `jain`, `eggetarian`, `nonveg`. Canonical allergens: `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`. Spice scale: `0`–`5`.)*

---

### Orders above ₹2,000 via REST and MCP

The payable total is the sum of catalog unit prices multiplied by quantities. For compatibility, new bills retain `subtotal` equal to `total_amount` and zero values for `delivery_fee` and `taxes`. Historical orders retain their original totals. At or below ₹2,000 one approval is sufficient.

1. Show the complete preview and obtain approval. Call `place_order` or `POST /api/orders` with the preview ID and `confirm_high_value=false`. Setting the flag early returns `FIRST_CONFIRMATION_REQUIRED`.
2. For a large order, expect `HIGH_VALUE_CONFIRMATION_REQUIRED` in the MCP result or REST HTTP 400 `detail`. No order has been placed. Read `details.quantity`, `details.total_amount`, `details.expires_at` and the **new** `details.confirmation_id`. Display the warning and obtain a separate approval before submitting that new ID with `confirm_high_value=true`.

The first ID is retired and the original deadline is unchanged. An edit, new preview or price change requires restarting checkout. After a lost response, check orders before retrying. External clients are responsible for obtaining both human approvals. Commerce enforces the two requests and single use of the IDs.

## 5. Genie Chat & Voice API Contract (M4, G1–G3)

* `POST /api/chat/stream` — SSE stream (`{message, session_id?, approval_id?, checkout_address?}`) emitting typed events:
  * `session` — `{session_id, title}`
  * `token` — `{delta}` (streamed assistant text delta)
  * `tool_call` — `{id, name, args}` (visible live MCP tool trace)
  * `tool_result` — `{id, name, args, result, is_error, latency_ms}`
  * `cart_updated` — latest cart snapshot (syncs live cart panel)
  * `order_placed` — created order snapshot (starts live order tracker SSE)
  * `done` — `{session_id, reply, approval, tool_calls_count, tool_trace, latency_ms, input_tokens, output_tokens, est_cost_usd}`
  * `error` — `{error}`
* `POST /api/chat` — non-streaming wrapper returning the final `done` payload.

### Cart food restrictions

Genie reads the current message before calling the model. Explicit recipient, diet, allergen, budget and common taste phrases update the order context. The private Genie tool `record_food_preferences` lets the model propose additional restrictions or taste notes with a quote from the current message. It cannot switch recipients or clear exclusions. It is absent from the eight public MCP tools.

The cart, menu, search, preview and chat completion expose `order_context`. Its fields are `recipient` (self, friend or shared), `diet`, `allergens`, `budget`, `max_total`, `additional_preferences`, `clarification_asked` and `unknown`. The profile supplies the city for self and shared orders. Friend orders start with an empty `city` field. Genie asks for it alongside other missing details. “Same city” uses the account city. A friend order needs a separate street or locality in the selected city. Search defaults to the order city. Cart additions, previews and placements require an open restaurant in that city. Changing the delivery city invalidates approvals. No radius or geocoding is applied. Temporary changes live in `cart_contexts` under the active cart ID. Startup creates the table. A new chat or removing the last dish keeps the context. Successful placement clears it in the order transaction.

- **Self** starts from the authenticated profile plus temporary restrictions.
- **Friend** starts without the account holder's food preferences. Genie asks once about missing diet, allergies and budget. A skipped field stays unknown. For allergies, `null` means unknown and `[]` means none reported. The preview warns about missing safety information.
- **Shared** applies the strictest supported diet and the union of exclusions. “Order for myself” switches back to personal requirements.

Commerce enforces known diet and allergen restrictions for all clients using the cart. Context changes invalidate previews, including high-value reconfirmations. The cart response lists incompatible items in `conflicts`. They remain removable and block checkout. The saved profile budget is advisory. Taste requests such as “less sugar” guide suggestions without making a nutritional guarantee. Extraction is limited to recognized phrases and model proposals, and catalog allergen tags may be incomplete.

Run `.venv/Scripts/python evals/check_approval.py --context` to exercise the guest flow with live OpenRouter inference and an isolated, synthetic cart.

### Delivery address selection

Genie restricts restaurant searches to open locations in the active delivery city. It calls MCP `get_menu` with `orderable_only=true` to enforce the same rule and exclude dietary and allergen conflicts. Direct menu browsing defaults to `orderable_only=false`.

When a saved address names another supported city, the cart flags `requires_delivery_address`. Preview opens the address editor without issuing a confirmation ID or changing the profile. An explicitly submitted address naming another city still fails with `CITY_MISMATCH`.

Self and shared orders start with the saved address. Friend orders have no default address. When `preview.requires_delivery_address` is true, show the bill and address editor only. Both `confirmation_id` and `expires_at` are null. The chat receipt allows an edit or cancellation, but cannot authorize placement.

Send the latest `session_id` and `approval_id` with `checkout_address` (up to 255 characters) and a message to either chat endpoint. This action never places an order. On success the backend stores the destination in the temporary cart context and requests a new preview. Even a high-value checkout restarts at step one. City or recipient changes clear the temporary selection. A city alone is insufficient. City checks use the supported city names and aliases, without geocoding.

Genie hides the address input from model tools and rejects model-supplied addresses, regardless of chat history. The checkout button or an explicit reply approves the displayed address together with the bill. Direct REST and external MCP clients can still supply `delivery_address` on preview and must obtain their own user approval.

### Genie checkout

Render approval controls only when the latest completed response has an `approval` object with `id`, `preview` and `second_step`. Return that ID as `approval_id` with the next message in the same session. First confirmation sends “Yes” and cancellation sends “No”. Reuse, missing IDs and expired previews cannot authorize checkout. A question or edit ends the pending approval unless the turn produces a fresh preview. Above ₹2,000 the first approval produces a different receipt for a second explicit confirmation. When `second_step` is true, send the exact amount, e.g. “Confirm ₹2,401” or “Confirm 2401”. A plain “Yes” repeats the warning. Use the latest receipt for every reply.

Run `.venv/Scripts/python evals/check_approval.py --high-value` for the isolated live test.

Genie excludes `place_order` from model tools. After validating approval, the backend calls it through the same authenticated MCP client. External clients still see all eight tools and handle their own consent. Startup creates the additive `genie_approvals` table.

Chat uses OpenRouter when `OPENROUTER_API_KEY` is set. `OPENROUTER_MODEL` defaults to `openrouter/free`, whose model selection may vary. Without that key, chat uses Gemini. Voice transcription still requires Gemini. Run `.venv/Scripts/python evals/check_approval.py` for an opt-in live test using synthetic data in an in-memory database.

### History, suggestions and voice
* `GET /api/chat/sessions` & `GET /api/chat/sessions/{session_id}` — persisted chat session history.
* `GET /api/suggestions` — IST time-of-day meal slot + G2 favorite-dish quick prompts.
* `POST /api/voice/transcribe` *(Bonus — currently deferred behind core M1–M6)* — accepts audio upload, transcribes English/Hinglish via Gemini 2.5 Flash, returns `{ok, transcript}`.


### Duplicate submissions and repeat orders

REST and MCP return the existing order with `already_placed: true` when its owner resubmits the successful placement ID. This does not clear a new cart or create another order.

For a total up to and including ₹2,000, the successful Genie response includes `repeat_approval_id`. Send it as `approval_id` with “Order again” in the same session. Retrying the original approval after placement also opens this prompt. The resulting card has a fresh approval ID and `preview.repeat_of` identifies the original order. “Okay” or “Yes” on that card requests one additional order. “No” leaves the original untouched. The offer expires with the source preview. Genie checks the cart, order context, menu, address and bill before using a new commerce confirmation.

Above ₹2,000, retries at either step never open a repeat prompt. Start a new checkout to order again. In-flight retries never authorize a second purchase.


### Order spending limits

- Recognized user instructions such as “under ₹300”, “budget is 300” and “300 ke andar” set an inclusive `order_context.max_total` in the existing temporary cart context. An explicit limit overrides the saved budget for this order. Shared meals use the lower of two explicit limits. The saved profile is unchanged. A new numeric budget updates the limit. A successful order clears it.
- Search and menu accept optional `quantity` (default 1) and `max_total` for a projected addition. They reserve the existing cart total and apply the tighter of the supplied and stored limits. `max_price` remains a per-unit filter. Browsing does not change the stored cap.
- REST and MCP cart writes can supply `max_total` to set or tighten the limit on a successful addition. Genie derives its persistent limit from the user's text. Attempts to exceed the cap return `BUDGET_EXCEEDED` with `max_total`, `projected_total` and `over_by` before changing the cart.
- Setting a quantity replaces the old line cost. An explicit restaurant replacement checks the replacement alone. If a new cap is below the existing total, removals and reductions remain possible. Preview and placement are blocked until the cart fits.

### Hybrid search setup and behavior

From the repo root, install backend/requirements.txt and run `python backend/scripts/setup_search.py` once before starting the server. The script downloads checksum-verified English MiniLM ONNX assets and caches normalized vectors under .search/. Include that directory in deployments or run setup during the build. Missing model assets leave lexical matching available with a log warning.

REST and MCP share the same search. Pass English dish keywords, quantity separately, and optional veg_only to narrow the active diet. Each sample or menu item has a match_type of exact, phrase, semantic, restaurant or browse. IDs match exactly. For semantic discovery, cosine scores must reach 0.48 for dishes or 0.52 for broad cuisine matches. These are local calibration values. Compare price and ETA on the same dish ID. Genie blocks same-turn additions of returned semantic suggestions and asks for selection.

Run `python -m pytest -q` for regressions. With an OpenRouter key, `python evals/check_search.py` uses an in-memory database and live model calls.

### Empty results

Restaurant search supports match_mode on REST and MCP. Use dish for named dishes, restaurant for a full restaurant name or ID, and auto (default) for hybrid discovery. A successful empty search retains restaurants=[] or dishes=[] and adds reason and message. Reasons are NO_MATCH, CITY_UNAVAILABLE, ALL_CLOSED, NO_ELIGIBLE_MATCH and BUDGET_EXCEEDED. Budget takes precedence only when an otherwise eligible match fails the price limit. Menu lookups are scoped to one restaurant. A chat batch with only empty searches uses the backend message directly.
