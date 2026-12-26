# Twiggy Genie — Execution Task Board

Status Legend: `[ ]` Pending | `[~]` In Progress | `[x]` Verified Done

---

## Phase 0: Workspace & Dataset Discovery
- [x] Verify HostelCode MCP connectivity & inspect workspace (`Dataset/`, `Docs/`).
- [x] Create persistent project memory (`Docs/PROJECT_MEMORY.md`, `Docs/API_AND_MCP_CONTRACTS.md`, `Docs/TASK_BOARD.md`).
- [x] Extract `Dataset/1797832421911-twiggy_genie_v1.zip` into `Dataset/extracted/twiggy_genie_v1/`.
- [x] Inspect dataset README, restaurant/dish JSON schemas, allergen/diet enums, prompt-injection samples, and all 40 intents.
- [x] Update `Docs/PROJECT_MEMORY.md` with verified dataset ground truth & Gemini API decision.
- [x] Verify local toolchain (`Python 3.12.4`, `Node v24.22.1`, `npm 11.21.1`, `git 2.52.0`).

## Phase 1: Database Schema, Seeder & Core Commerce API (M1, M2, M5 Core)
- [x] Scaffold clean layered `backend/` package (`config`, `db`, `models`, `guardrails`, `auth`, `services`, `api`, `mcp`, `agent`).
- [x] Implement Postgres/SQLite async schema (`users`, `auth_tokens`, `restaurants`, `dishes`, `carts`, `cart_items`, `order_confirmations`, `orders`, `order_items`).
- [x] Write & verify idempotent dataset seeder (`backend/scripts/seed.py` -> 120 restaurants, 3,000 dishes).
- [x] Implement Auth (`signup`, `login`, `profile`, `POST /api/eval/token`) with per-user isolation.
- [x] Implement Guardrails module (`diet`, `allergens`, `closed_restaurant`, `high_value_2000`, `prompt_injection_sanitizer`).
- [x] Implement Commerce service (ETA calculation, search filters, cart ops, `preview_order` with `cart_hash`+TTL, `place_order`, deterministic order simulator).
- [x] **Gate 1+2:** Verified 5/5 clean `pytest` pass (0 failures, 0 errors, 8.13s).

## Phase 2: Remote MCP Server (M3)
- [x] Mount official MCP Python SDK v2 Streamable HTTP server at `/mcp` with per-user Bearer token extraction & no-307 path middleware.
- [x] Expose all 8 typed MCP tools delegating to the Commerce/Guardrails service layer.
- [x] Verified `/mcp` 401 auth, `initialize`, `tools/list`, `get_menu(R001)`, and code-blocked `add_to_cart(D0002)` in `pytest`.
- [x] Created `Docs/LOGIC_AUDIT.md` tracking resolved findings (R1–R4) and v1 heuristics (L1–L7) for v2 eval-driven hardening.

## Phase 3: Genie Agent & Streaming Web App (M4 Core — Concrete Foundation First)
- [x] Build `TwiggyMCPClient` (`backend/app/agent/mcp_client.py`) calling live `/mcp` over Streamable HTTP JSON-RPC with per-user Bearer auth.
- [x] Build Gemini 2.5 Flash Genie Agent (`backend/app/agent/genie.py`) & Next.js frontend (`frontend/`, verified `npm run build` exit 0).
- [x] **Tier-1 Correctness & Safety Hardening (Offline Verified):**
  - [x] Decouple `stream_chat_turn` from open DB transactions (short-lived DB sessions + SQLite WAL mode + remove duplicate cart DB read).
  - [x] Add shared `build_genai_client()` auto-supporting `AQ.` Vertex Express and `AIza` AI Studio keys.
  - [x] Fix stream `usage_metadata` token-count wipeout & empty-stream `UnboundLocalError`.
  - [x] Enforce same-turn `place_order` lock (`USER_CONFIRMATION_REQUIRED`) & unverified `delivery_address` override guard (`UNVERIFIED_ADDRESS_OVERRIDE`) in `genie.py` code.
  - [x] Offline regression suite green: **8/8 `pytest` passed in 14.17s** (0 errors, 0 DB locks).
- [~] **Post-v1 Weak Cases & Discussion Pass (See `Docs/V1_KNOWN_WEAK_CASES.md`):**
  - [ ] Backend Known Weak Logics: `W1` (search), `W2` (cart-wide budget), `W3` (dish-name allergen fallback), `W4` (ETA check).
  - [ ] Frontend Broken Edge Cases: `F1` (mobile cart/tracker), `F2` (stale profile modal), `F3` (markdown rendering).
  - [ ] Deployment & Live Loop: `D1` (working LLM API key — `aiplatform.googleapis.com` enabled, currently `403 BILLING_DISABLED` on `AQ.`), `D2` (Neon Postgres + cloud deploy), `D3` (external `/mcp` client test).
- [ ] *(Deferred until core M1–M6 is solid)* Bonus features polishing (Voice/Hinglish/time-of-day).

## Phase 4: End-to-End Eval Harness (M6)
- [x] Build reproducible `evals/run_evals.py` running >=25 (up to 40) intents end-to-end via `POST /api/eval/token` + Genie/MCP.
- [ ] Run 3-intent live smoke eval & record Baseline (v1) metrics (waiting on `D1` working API key).
- [ ] Analyze real failures, apply targeted fixes, re-run (v2), and document one concrete failure+fix for the walkthrough.

## Phase 5: Deployment & Documentation (Engineering 10 pts)
- [ ] Write production-grade `README.md` (with eval table + how to get test token + MCP client config) and `ARCHITECTURE.md`.
- [ ] Deploy Backend + MCP + Neon Postgres + Next.js Frontend live.
- [ ] Smoke-test live `/api/eval/token`, live `/mcp`, and live Genie UI.
- [ ] Push clean public GitHub repo (created post-brief).

---

## Eval Run Log (For README & Walkthrough)

| Run | Date | Model | Intents Run | Task Success | Constraint Violations | Avg Tool Calls | Avg Latency | Est. Cost | Key Change |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| v1 | TBD | TBD | 0 | - | - | - | - | - | Baseline |
