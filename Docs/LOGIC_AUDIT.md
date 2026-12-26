# Twiggy Genie — Logic Audit, Diagnosis & Hardening Log

> **Purpose:** Single engineering record of (1) skills & methodology applied, (2) root-cause bug diagnoses & verified fixes, (3) Tier-1 correctness/safety hardening, and (4) tracked v1 heuristics for eval-driven v2 upgrades. Feeds `ARCHITECTURE.md`, `README.md`, and the Judges Walkthrough.

---

## 0. Operating Strategy & Skills Used

* **Concrete-Foundation-First Priority:** Do NOT chase bonus points or full-rubric polish prematurely. Lock core correctness, safety invariants, and verified M1–M6 fundamentals first; layer bonus features and optimizations onto a rock-solid base.
* **Skills Applied from Workspace (`@extra/4_skills`):**
  * `mattpocock/diagnosing-bugs` — Red-capable feedback loop, root-cause diagnosis before claiming permanent fixes, and seam-level regression tests for every bug.
  * `mattpocock/codebase-design` — Deep modules and clean seams (specifically decoupling multi-second LLM/MCP streaming from short-lived DB transactions).
  * `ponytail` — Smallest root-cause fix in shared functions rather than scattered patches; avoid YAGNI bloat; mark intentional v1 ceilings cleanly.
  * `emilkowalski/break-ui` — Worst-case UI stress-testing checklist (mobile viewport, stale modal state, raw markdown, long text) scheduled for the UI polish pass.
  * `mattpocock/code-review` — Two-axis pre-submission audit (Code Standards vs. Spec) after core evals pass.

---

## A. Resolved Engineering Findings (Root-Cause Diagnosed & Hardened)

| # | Area | Symptom Observed | True Root Cause | Permanent Fix & Regression Seam |
| :-: | :--- | :--- | :--- | :--- |
| R1 | MCP SDK v2 Transport Security (`mcp_server.py`) | `421 Misdirected Request: Invalid Host header` on `/mcp` | `mcp>=2.0` enables DNS rebinding Host allowlist by default (breaks non-localhost/cloud grader hosts). | Passed `TransportSecuritySettings(enable_dns_rebinding_protection=False)` on `streamable_http_app()`. Verified by `test_mcp_endpoint_requires_bearer_and_lists_8_tools`. |
| R2 | `/mcp` Redirect Trap (`main.py`) | Mounted Starlette sub-app returns `307` on `POST /mcp` without trailing slash. | ASGI mount prefix mismatch drops `Authorization` header on some HTTP clients during redirect. | Added `NormalizeMCPPathMiddleware` rewriting `/mcp` -> `/mcp/` in-place. Verified by direct `POST /mcp` test. |
| R3 | Async SQLAlchemy Cart Refresh (`commerce.py`) | Stale empty `cart.items` after `add_to_cart`, then `MissingGreenlet` after `db.expire_all()`. | `expire_on_commit=False` left `cart.items` stale; `expire_all()` expired `user` causing lazy-load on `user.id`. | Targeted `db.expire(cart)` + `populate_existing=True`. Verified by isolation & confirmation tests. |
| R4 | AnyIO Task Group Teardown (`tests/`) | `RuntimeError: Attempted to exit cancel scope in a different task` | `pytest-asyncio` ran fixture enter/exit across different tasks while MCP `session_manager.run()` held an AnyIO cancel scope. | Wrapped lifespan in same-task `@asynccontextmanager open_client()`. Verified 0 teardown errors. |
| R5 | DB Lock Contention & Long-Held Transactions (`commerce.py`, `db.py`, `genie.py`, `chat_routes.py`) | `sqlite3.OperationalError: database is locked` when Genie called `/mcp` `add_to_cart` & `preview_order`. | **Two causes:** (1) `view_cart()` called `_get_or_create_cart()` doing uncommitted `INSERT INTO carts`; (2) `stream_chat_turn` held an open `AsyncSession` transaction across multi-second Gemini + `/mcp` awaits (also a Neon connection-pool starvation risk in prod). | (1) Made `view_cart`/`preview_order`/`place_order` strictly read-only (`_get_cart_readonly`). (2) Refactored `stream_chat_turn` seam to accept `user_id` and use short-lived DB sessions (0 open DB sessions during LLM/MCP I/O) + reused `add_to_cart`/`view_cart` tool outputs instead of duplicate DB queries. (3) Enabled SQLite `PRAGMA journal_mode=WAL`, `busy_timeout=20000`, `foreign_keys=ON` on connect. |
| T2 | Vertex AI Express Key Routing (`config.py`, `genie.py`) | `.env` uses `AQ.` Vertex Express API key while `genai.Client(api_key=...)` defaults to AI Studio (`AIza...`). | `google-genai` requires `vertexai=True` for `AQ.` Vertex Express keys. | Added shared `build_genai_client()` auto-detecting `api_key.startswith("AQ.")` (with optional `GEMINI_USE_VERTEXAI` override) used by both chat and voice. |
| T3 | Stream Token-Count Wipeout (`genie.py`) | `input_tokens`/`output_tokens` reset to `0` (or `UnboundLocalError` on empty stream). | `else: round_in, round_out = 0, 0` overwrote valid counts whenever a trailing chunk had `usage_metadata=None`. | Initialized `round_in = round_out = 0` before stream loop and only updated when metadata counts are non-None. Regression tested. |
| T4 | Prompt-Only Chat Safety Gaps (`genie.py`) | Catalog prompt injection could trick LLM into same-turn `place_order` or forged `preview_order(delivery_address="221B Baker Street")`. | Enforcement lived only in the system prompt, not in deterministic Python at the agent-to-MCP seam. | Added deterministic guards in `genie.py`: (1) Block `place_order` (`USER_CONFIRMATION_REQUIRED`) if `preview_order`/`add_to_cart`/`search_restaurants`/`get_menu` ran in the same turn (preserves direct `/mcp` grader flow); (2) Block `preview_order(delivery_address=...)` (`UNVERIFIED_ADDRESS_OVERRIDE`) unless override tokens appear in user-authored chat messages. Regression tested. |

---

## B. Tracked v1 Heuristics & UI Debt (Active Discussion in `Docs/V1_KNOWN_WEAK_CASES.md`)

> **Live Decision Workbook:** For inline problem-by-problem discussion and locked solutions (`W1–W4`, `F1–F3`, `D1–D3`), see `Docs/V1_KNOWN_WEAK_CASES.md`.

| ID | File / Module | Current v1 Logic | Known Weakness / Failure Mode | Planned v2 Fail-Safe Upgrade | Priority |
| :-: | :--- | :--- | :--- | :--- | :---: |
| L1 | `services/commerce.py` (`search_restaurants`, `get_menu`) | Substring match (`q_lower in dish.name.lower()`) | Multi-word natural queries (`"light jain lunch"`, `"spicy paneer bowl"`) return 0 hits even when safe dishes exist. | Pre-filter hard constraints first, then tokenized overlap + Indian food synonym map (`light`, `sweet`, `prawn`) + fuzzy restaurant match. | High |
| L2 | `guardrails.py` (`evaluate_dish_safety`) | Checks `dish.allergens` array + `veg_type == 'egg'`. | If a dish names an allergen (`"Prawn Curry"`, `"Peanut Chutney"`) with an incomplete `allergens` tag, it could slip through. | Add defensive dish-name allergen keyword fallback layered on top of structured `allergens` tags. | High |
| L3 | `guardrails.py` (`sanitize_catalog_text`) | Static regex list matching known injection phrasings. | Novel hidden-test injections with unseen phrasing bypass regex. | Already backed by `<untrusted_catalog_text>` delimiters + T4 deterministic code locks in `genie.py` + `commerce.py`; expand patterns if evals reveal leaks. | Medium |
| L4 | `services/commerce.py` | Catalog prices are final. | Unit price alone can miss multi-item budget overruns. | Check the projected cart total against the explicit limit. | High |
| L5 | `services/commerce.py` (`estimate_travel_minutes`) | Fixed `max(5, round(dist_km * 3.5))`. | Straight-line Haversine underestimates urban road distance (~1.3x Manhattan factor). | Calibrate against `intents.json` 30-min ETA tasks and verify realistic road-distance factor. | Medium |
| L6 | `services/commerce.py` (`get_preference_memory`) | Simple `Counter` over last 15 orders. | Treats old orders equally to recent ones. | Add recency decay after core M1–M6 evals pass. | Low |
| U1 | `frontend/src/components/AuthProfileModal.tsx` | `useState(user?.city)` initialized once on mount. | Shows stale defaults after async profile hydration until page refresh. | Sync modal form state in `useEffect` whenever `open` / `user` changes (`break-ui`). | Medium |
| U2 | `frontend/src/app/page.tsx` | Cart & Order Tracker wrapped in `hidden lg:block`. | Completely unreachable on viewports `<1024px` (mobile/narrow split-screen). | Add responsive mobile drawer/tab toggle for Cart & Tracker (`break-ui`). | Medium |
| U3 | `frontend/src/app/page.tsx` | Renders chat text with `whitespace-pre-wrap` only. | Shows raw `**yes**` and markdown bullets literally. | Lightweight safe inline Markdown renderer (bold, bullets, line breaks — no `dangerouslySetInnerHTML`). | Medium |
| Y1 | `backend/app/api/chat_routes.py` | Unused `/api/chat/sessions` endpoints. | Built before any frontend session-switcher exists (YAGNI). | Keep minimal or wire session picker only after core M1–M6 passes. | Low |
