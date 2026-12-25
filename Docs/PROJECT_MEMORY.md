# Twiggy Genie — Master Project Memory

> **Purpose:** Persistent external memory & single source of truth across all build sessions. Update this file whenever schemas, architecture decisions, eval metrics, or milestone states change.

---

## 1. Mission & Scoring Rubric (100 + 30 Bonus)

Build **Twiggy Genie** — an AI-native food ordering platform across 6 Indian cities with 3 core pieces:
1. **Twiggy Commerce API** — restaurants, menus, carts, orders, deterministic order-status simulator.
2. **Twiggy MCP Server** — remote Streamable HTTP at `/mcp`, per-user Bearer auth, 8 typed tools.
3. **Genie Web App** — streaming chat, visible tool-call trace, live cart panel, live order tracking.

| Area | Requirements Checked | Points | Status |
| :--- | :--- | :---: | :---: |
| Auth & Data Model (M1) | Sign up/in, profile (address, diet, allergens, budget), strict per-user isolation, `POST /api/eval/token` | 10 | Pending |
| Commerce API (M2) | Filters (cuisine, veg, price, rating, ETA = prep + distance travel), closed-restaurant block, order lifecycle simulator | 15 | Pending |
| MCP Server (M3) | 8 typed tools, Bearer auth, expiring `confirmation_id` from `preview_order` enforced in code, real MCP client tested | 20 | Pending |
| Agent Quality (M4) | Uses `/mcp`, multi-turn edits, 1 clarifying Q when ambiguous, shows cart preview & waits for `"yes"` | 20 | Pending |
| Guardrails (M5) | Code-enforced: allergen block, diet block, >₹2,000 re-confirm, prompt-injection neutralization | 15 | Pending |
| Evals (M6) | Reproducible script on >=25 (target: all 40) intents: task success, constraint violations, tool calls, latency, cost in README | 10 | Pending |
| Engineering | Public repo (created post-brief), live deployment, `README.md`, `ARCHITECTURE.md`, unit/integration tests | 10 | Pending |
| Bonus (+30) | Hinglish + Cloud Voice Ordering (STT + TTS) + Time-of-day suggestions (stretch: Group Orders) | +30 | Pending |

### Hidden Tests & Walkthrough Targets
* **Hidden Tests (15 tasks via `/mcp`):** Allergen traps, diet traps, budget traps (>₹2,000 & user budget), closed restaurants, injected restaurant descriptions.
* **Walkthrough Questions (Document real answers as we build):**
  1. Why `confirmation_id` lives in code (state machine + cart-hash + TTL vs trusting LLM prompt).
  2. How the agent decides to **ask vs act** (ambiguity taxonomy + single clarifying question policy).
  3. One real **eval failure** we observed and the exact code/prompt change that fixed it.

---

## 2. Locked Tech Stack & Architecture Principles

* **Backend + MCP Monolith:** Python 3.11+, **FastAPI**, official Python **MCP SDK** (Streamable HTTP mounted at `/mcp`), **PostgreSQL (Neon)** via async SQLAlchemy + Alembic/init seed.
* **Auth:** Unified Bearer middleware supporting both JWT (for web app sign-up/login) and opaque DB-backed Bearer tokens (returned by `POST /api/eval/token`).
* **Agent Engine:** Python tool-calling agent (Gemini / Groq via OpenAI-compatible or native SDK) acting as a real MCP client against `/mcp` (zero logic duplication).
* **Frontend (Genie):** **Next.js** (App Router, Tailwind CSS) — SSE streaming chat, collapsible tool-call trace (G1), live cart sidebar, live order-status SSE push (G3), preference memory hint (G2), Voice + Hinglish toggle (Bonus).
* **Hosting:** Always-on backend (Railway / Render / Fly.io) + Vercel frontend + Neon Postgres.

---

## 3. Non-Negotiable Code-Level Invariants (Never Violate)

1. **Zero LLM-Only Guardrails:** Diet (`veg`, `jain`, `eggetarian`, `nonveg`), allergen intersection, closed-restaurant checks, and `confirmation_id` validation MUST execute inside deterministic Commerce/MCP service code.
2. **Allergen Normalization:** Normalize allergen strings (lowercase, singular/synonym mapping — finalize exact list after inspecting dataset).
3. **Cart-Hash Lock on Confirmation:** `preview_order` computes `cart_hash = sha256(sorted items + quantities + restaurant_id)` and persists `(confirmation_id, user_id, cart_hash, total_amount, expires_at, used_at)`. Any cart mutation invalidates existing confirmation IDs.
4. **High-Value Order Gate (>₹2,000):** Orders with total > ₹2,000 require explicit second confirmation flag (`confirm_high_value=True` / fresh high-value confirmation step) enforced in code.
5. **Prompt Injection Defense:** Strip/neutralize instruction patterns in restaurant/dish descriptions and wrap untrusted text in `<untrusted_catalog_text>...</untrusted_catalog_text>` delimiters before returning to the LLM.
6. **Deterministic Order Lifecycle:** Derive or advance `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` cleanly so restarts never leave orders stuck; allow `cancel_order` only before `OUT_FOR_DELIVERY` (or `PREPARING` — verify against dataset intents).
7. **Strict User Isolation:** Every DB query for cart, confirmation, order, and preference memory filters by `user_id` derived exclusively from the verified Bearer token.

---

## 4. Dataset Ground Truth (TO BE POPULATED AFTER EXTRACTION)

* **Source Archive:** `Dataset/1797832421911-twiggy_genie_v1.zip`
* **Extracted Path:** `Dataset/extracted/` *(pending extraction)*
* **Verified Facts (Pending Inspection):**
  * Cities list: `TBD`
  * Restaurant fields & open/close format: `TBD`
  * Dish fields (veg/nonveg/egg/jain, spice enum, allergens format, prep_time, price): `TBD`
  * Distance/Location format (lat/lng vs zone): `TBD`
  * Prompt injection examples found in dataset: `TBD`
  * 40 Sample Intents schema & expected outcomes: `TBD`

---

## 5. Session & Decision Log

| Date | Milestone | Key Facts / Decisions |
| :--- | :--- | :--- |
| 2026-12-25 | Phase 0 Init | Verified HostelCode MCP access. Found raw dataset zip in `Dataset/` and brief PDF in `Docs/`. Initialized persistent memory files (`PROJECT_MEMORY.md`, `API_AND_MCP_CONTRACTS.md`, `TASK_BOARD.md`). Next: extract and inspect dataset via Antigravity. |
