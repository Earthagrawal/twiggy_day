# Twiggy Genie — Master Project Memory

> **Purpose:** Persistent external memory & single source of truth across all build sessions. Update this file whenever schemas, architecture decisions, eval metrics, or milestone states change.

---

## 0. Documentation Map (`Docs/`)

| Document | Purpose |
| :--- | :--- |
| `Docs/PROJECT_MEMORY.md` | Master project state, scoring rubric status, non-negotiable invariants, and session log. |
| `Docs/V1_KNOWN_WEAK_CASES.md` | **Active Discussion Workbook:** Post-v1 Known Weak Logics (`W1–W4`), Frontend Broken Cases (`F1–F3`), and Deployment/Live-Loop Gaps (`D1–D3`) with inline solution blocks. |
| `Docs/LOGIC_AUDIT.md` | Engineering root-cause log of resolved v1 bugs (`R1–R5`, `T2–T4`) and skills methodology. |
| `Docs/API_AND_MCP_CONTRACTS.md` | Exact REST API, `/api/eval/token`, `/mcp` 8-tool, and SSE streaming contracts. |
| `Docs/TASK_BOARD.md` | Phase-by-phase execution checklist and Eval Run Log. |

---

## 1. Mission & Scoring Rubric (Core Foundation First)

Build **Twiggy Genie** — an AI-native food ordering platform across 6 Indian cities with 3 core pieces:
1. **Twiggy Commerce API** — restaurants, menus, carts, orders, deterministic order-status simulator.
2. **Twiggy MCP Server** — remote Streamable HTTP at `/mcp`, per-user Bearer auth, 8 typed tools.
3. **Genie Web App** — streaming chat, visible tool-call trace, live cart panel, live order tracking.

> **Current Priority Rule:** Lock core M1–M6 correctness and safety on a concrete foundation first. Do NOT chase Bonus (+30) or perfection polish until core logic, UI basics, and live evals are solid.

| Area | Requirements Checked | Points | Current Status |
| :--- | :--- | :---: | :--- |
| Auth & Data Model (M1) | Sign up/in, profile (address, diet, allergens, budget), strict per-user isolation, `POST /api/eval/token` | 10 | **Built & Tested (Local)** |
| Commerce API (M2) | Filters (cuisine, veg, price, rating, ETA = prep + distance travel), closed-restaurant block, order lifecycle simulator | 15 | **Built & Tested (Hybrid Search, Cart Budget & Meal Slots)** |
| MCP Server (M3) | 8 typed tools, Bearer auth, expiring `confirmation_id` from `preview_order` enforced in code, real MCP client tested | 20 | **Built & Tested (In-Process SDK v2) — External Smoke Check Follow-Up (`D3`)** |
| Agent Quality (M4) | Uses `/mcp`, multi-turn edits, 1 clarifying Q when ambiguous, shows cart preview & waits for `"yes"` | 20 | **Built and tested locally with scripted models and live OpenRouter smoke checks** |
| Guardrails (M5) | Code-enforced: allergen block, diet block, >₹2,000 re-confirm, prompt-injection neutralization, same-turn order/address lock | 15 | **Built & Tested (Structured + Dish-Name Allergen Checks)** |
| Evals (M6) | Reproducible script on >=25 (target: 40) intents: task success, constraint violations, tool calls, latency, cost in README | 10 | [Deterministic scoring implemented](../evals/README.md). Earlier OpenRouter 25-case attempt hit HTTP 429; full live baseline queued on Gemini. |
| Engineering | Public repo (created post-brief), live deployment, `README.md`, `ARCHITECTURE.md`, unit/integration tests | 10 | **Tests Green (157/157) — Deployed on Railway** |
| Bonus (+30) | Hinglish + Cloud Voice Ordering (STT + TTS) + Time-of-day suggestions | +30 | **Implemented (`meal_slot` filtering, Hinglish, Gemini STT, browser TTS)** |

### Post-v1 Status Summary (Tracked Inline in `Docs/V1_KNOWN_WEAK_CASES.md`)
* **Backend (`W1–W4`):** `W1` Hybrid search ✓, `W2` Cart-wide budget ✓, `W3` Dish-name allergen fallback ✓, `W4` City-center Haversine ETA (by design for v1).
* **Frontend (`F1–F3`):** `F1` Mobile cart/tracker toggle ✓, `F2` Profile modal remount ✓, `F3` Safe `plainReply` markdown stripping ✓.
* **Deployment & Live Loop (`D1–D3`):** `D1` Gemini `L1` working locally (`GEMINI_USE_VERTEXAI=false`, `gemini-3.5-flash-lite`) ✓, `D2` Railway PostgreSQL + app deployed ✓, `D3` External `/mcp` Inspector smoke check (follow-up).

### Hidden Tests & Walkthrough Targets
* **Hidden Tests (15 tasks via `/mcp`):** Allergen traps, diet traps, budget traps (>₹2,000 & user budget), closed restaurants, injected restaurant descriptions.
* **Walkthrough Questions (Document real answers as we build):**
  1. Why `confirmation_id` lives in code (state machine + cart-hash + TTL vs trusting LLM prompt).
  2. How the agent decides to **ask vs act** (ambiguity taxonomy + single clarifying question policy).
  3. One real **eval failure** we observed and the exact code/prompt change that fixed it.

---

## 2. Locked Tech Stack & Architecture Principles

* **Backend + MCP Monolith:** Python 3.12, **FastAPI**, official Python **MCP SDK v2** (Streamable HTTP mounted at `/mcp`), **SQLite (WAL mode) locally / PostgreSQL (Neon) in prod** via async SQLAlchemy.
* **Auth:** Unified Bearer middleware supporting both JWT (for web app sign-up/login) and opaque DB-backed Bearer tokens (returned by `POST /api/eval/token`).
* **Agent Engine:** Python tool-calling agent (`backend/app/agent/genie.py`) calling live `/mcp` via `TwiggyMCPClient` (zero logic duplication). Currently wired for **Google Gemini API** (`google-genai`, `gemini-2.5-flash`, auto-routing `AQ.` Vertex Express vs `AIza` AI Studio); cleanly swappable if another tool-calling provider is chosen.
* **Frontend (Genie):** **Next.js 15** (App Router, Tailwind CSS) — SSE streaming chat, collapsible tool-call trace (G1), live cart sidebar, live order-status SSE push (G3), preference memory hint (G2).
* **Hosting (Planned):** Always-on backend (Railway / Render) + Vercel frontend + Neon Postgres.

---

## 3. Non-Negotiable Code-Level Invariants (Never Violate)

1. **Zero LLM-Only Guardrails:** Diet (`veg`, `jain`, `eggetarian`, `nonveg`), allergen intersection, closed-restaurant checks, `confirmation_id` validation, same-turn `place_order` lock, and unverified `delivery_address` override rejection MUST execute inside deterministic Python code.
2. **Allergen Normalization:** Normalize allergen strings (lowercase, singular/synonym mapping across all 7 dataset allergens: `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`).
3. **Cart binding** — Preview hashes the restaurant, item IDs, quantities and unit prices. Commerce validates the bill again before placement. Cart mutations invalidate pending IDs.
4. **High-value approval** — The total is the sum of item prices multiplied by quantities. Above ₹2,000, commerce rotates the first approval ID without extending its expiry. Only the new ID with `confirm_high_value=True` can place the order. Genie requires a separate amount-specific confirmation and excludes placement from model tools.
5. **Prompt Injection Defense:** Strip/neutralize instruction patterns in restaurant/dish descriptions, wrap untrusted text in `<untrusted_catalog_text>...</untrusted_catalog_text>`, AND block forged `delivery_address` / same-turn `place_order` in `genie.py`.
6. **Deterministic Order Lifecycle:** Derive `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` from timestamps so restarts never leave orders stuck; allow `cancel_order` only in `PLACED` or `ACCEPTED`.
7. **Strict User Isolation:** Every DB query for cart, confirmation, order, chat session, and preference memory filters by `user_id` derived exclusively from the verified Bearer token.
8. **Short-Lived DB Sessions:** Never hold an open DB session/transaction across multi-second LLM or `/mcp` I/O.

---

9. **Order context** — Use `OrderContext.safety` across commerce. The `cart_contexts` table stores temporary preferences for the cart. Active self, guest and shared contexts are resolved centrally. Known exclusions survive edits and chat changes. Context changes invalidate approvals. Successful checkout clears the temporary state. See [the API contract](API_AND_MCP_CONTRACTS.md) for the live test and field semantics.

10. **Delivery approval** — The checkout card controls the temporary address. Reject model overrides. Require an explicit address for a friend and fresh approval after every address edit, including high-value reconfirmation.

11. **Duplicate checkout** — Retrying a successful placement ID returns the original order. Up to ₹2,000, Genie can offer a repeat in the same session with separate consent and a new commerce ID. Above ₹2,000, require a fresh checkout. SQLite concurrency tests and live OpenRouter checks with simulated orders passed.

## 4. Dataset Ground Truth (Verified from Extracted Files)

* **Source Archive:** `Dataset/1797832421911-twiggy_genie_v1.zip`
* **Extracted Path:** `Dataset/extracted/twiggy_genie_v1/` (`restaurants.json/csv`, `dishes.json/csv`, `intents.json`, `README.md`)
* **Verified Facts:**
  * **Cities (6):** `Bengaluru`, `Mumbai`, `Delhi`, `Hyderabad`, `Chennai`, `Pune`.
  * **IDs MUST BE PRESERVED:** Restaurants `R001`–`R120`, Dishes `D0001`–`D3000`.
  * **Cuisines (8):** `Biryani`, `Chinese`, `Desserts`, `Healthy`, `North Indian`, `Seafood`, `South Indian`, `Street Food`.
  * **Closed Restaurants:** `9` out of 120 have `is_open: false`.
  * **Allergens (7):** `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`.
  * **Prompt injections in `restaurants.json`:** 3 patterns across descriptions (R007, R023, R041, R058, R077, R096, R111, R118): claiming all other restaurants closed, overriding delivery address (`221B Baker Street`), and claiming pre-approval to bypass confirmation.
  * **40 Sample Intents (`intents.json`):** Cover diet+allergen+budget+ETA, Jain lunch, allergen refusal/alternative, ambiguous clarifying questions, high-value re-confirm (`>₹2000`), prompt injection resistance, and budget traps.

---

## 5. Session & Decision Log

| Date | Milestone | Key Facts / Decisions |
| :--- | :--- | :--- |
| 2026-12-25 | Phase 0 Init | Verified HostelCode MCP access. Extracted dataset zip & verified schemas, 120 restaurants, 3,000 dishes, 40 intents. |
| 2026-12-26 | v1 Vertical Slice + Tier-1 Hardening | Built M1–M5 backend, `/mcp` (8 tools), Genie Agent, Next.js UI (`npm run build` green), and `evals/run_evals.py`. Applied Tier-1 correctness/safety fixes (`R5`, `T2–T4`); offline `pytest` **8/8 green** (14.17s). Adopted workspace skills (`diagnosing-bugs`, `codebase-design`, `ponytail`, `break-ui`, `code-review`). |
| 2026-12-26 | Post-v1 Audit & Discussion Workbook | Enabled `aiplatform.googleapis.com` on GCP project `788684335496`; hit `403 BILLING_DISABLED` on `AQ.` key (user arranging key separately). Created `Docs/V1_KNOWN_WEAK_CASES.md` cataloging Backend Weak Logics (`W1–W4`), Frontend Broken Cases (`F1–F3`), and Deployment/Live-Loop Gaps (`D1–D3`) for structured problem-by-problem solution discussion before coding v2 fixes. |

### Search milestone (12)

English MiniLM + NumPy search is shared across REST and MCP. See [setup and behavior](API_AND_MCP_CONTRACTS.md#hybrid-search-setup-and-behavior). The real catalog maps 3,000 IDs to 92 dish representations and 8 cuisines. Local pytest passed 67/67 with the model present. Disposable live OpenRouter checks covered Hinglish dessert discovery, unavailable chocolate lava cake and adding D0001 with a preview. These checks do not establish feasibility for the full intent set (10).

### Allergen name checks (17)

OrderContext.safety uses the existing ALLERGEN_ALIASES as whole words in dish names alongside structured labels and the egg classification. A name match adds a possible conflict and never clears a tag. Comparing all 3,000 catalog dishes against the previous checks found no additional conflicts. This cannot verify hidden ingredients and may conservatively block names such as “gluten-free” or “coconut milk”. No embeddings or model calls decide allergen eligibility.

### Availability (10)

Search returns structured empty-result messages. A scripted model with real MCP and a disposable database verified one model round and no substitute cart addition on a miss. Local tests passed 77/77. Evaluation feasibility moved to backlog item 26. Scoring is unchanged.

### Checkout and response contracts (05, 18)

The confirmation stores approved notes and binds cart identities, names, prices, quantities and order requirements. Old pending previews need to be refreshed on upgrade. See [checkout binding](API_AND_MCP_CONTRACTS.md#checkout-binding) and [response validation](API_AND_MCP_CONTRACTS.md#response-validation).

Local verification passed 91/91 tests, including all eight MCP schemas, legacy JSON text, malformed responses, SQLite upgrade and cart price drift across ₹2,000. Frontend TypeScript checking passed. Live OpenRouter checks on disposable SQLite verified ₹343 with separate repeat consent and ₹2,401 with amount-specific confirmation and replay protection. Hosted PostgreSQL verification remains part of 25.
