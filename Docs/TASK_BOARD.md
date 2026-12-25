# Twiggy Genie — Execution Task Board

Status Legend: `[ ]` Pending | `[~]` In Progress | `[x]` Verified Done

---

## Phase 0: Workspace & Dataset Discovery
- [x] Verify HostelCode MCP connectivity & inspect workspace (`Dataset/`, `Docs/`).
- [x] Create persistent project memory (`Docs/PROJECT_MEMORY.md`, `Docs/API_AND_MCP_CONTRACTS.md`, `Docs/TASK_BOARD.md`).
- [ ] Extract `Dataset/1797832421911-twiggy_genie_v1.zip` into `Dataset/extracted/`.
- [ ] Inspect dataset README, restaurant/dish JSON schemas, allergen/diet enums, prompt-injection samples, and all 40 intents.
- [ ] Update `Docs/PROJECT_MEMORY.md` & `Docs/API_AND_MCP_CONTRACTS.md` with verified dataset ground truth.
- [ ] Verify local toolchain (`python`, `node`, `git`, Neon DB connection string / local fallback, LLM API key).

## Phase 1: Database Schema, Seeder & Core Commerce API (M1, M2, M5 Core)
- [ ] Scaffold clean layered `backend/` package (`config`, `db`, `models`, `services`, `api`, `mcp`, `agent`).
- [ ] Implement Postgres schema (SQLAlchemy async): `users`, `auth_tokens`, `restaurants`, `dishes`, `carts`, `cart_items`, `order_confirmations`, `orders`, `order_items`, `chat_sessions`.
- [ ] Write idempotent dataset seed script (`backend/scripts/seed.py`) loading 120 restaurants & 3,000 dishes.
- [ ] Implement Auth (`signup`, `login`, `profile`, `POST /api/eval/token`) with per-user isolation.
- [ ] Implement Guardrails module (`diet`, `allergens`, `closed_restaurant`, `high_value_2000`, `prompt_injection_sanitizer`).
- [ ] Implement Commerce service (ETA calculation, search filters, cart ops, `preview_order` with `cart_hash`+TTL, `place_order`, deterministic order simulator).
- [ ] **Gate 1:** Run `pytest` on Auth, Commerce, ETA, Guardrails, and Confirmation state machine.

## Phase 2: Remote MCP Server (M3)
- [ ] Mount official MCP Python SDK Streamable HTTP server at `/mcp` with per-user Bearer token extraction.
- [ ] Expose all 8 typed MCP tools delegating to the Commerce/Guardrails service layer.
- [ ] **Gate 2:** Test end-to-end against `/mcp` using automated MCP client test suite (simulating the 15 hidden trap scenarios) + manual check in MCP Inspector.

## Phase 3: Genie Agent & Streaming Web App (M4, G1–G3, Bonus)
- [ ] Build Genie agent connected to `/mcp` with strict system policy (ask 1 clarifying Q when ambiguous, multi-turn cart edits, always show preview & wait for `"yes"`).
- [ ] Add preference memory from past orders (G2) & SSE live order status push (G3).
- [ ] Add Hinglish + Cloud Voice (STT/TTS) + time-of-day suggestions (Bonus +30).
- [ ] Build clean Next.js frontend: streaming chat, visible collapsible tool-call trace, live cart sidebar, profile/auth modal, order tracker, mic button.
- [ ] **Gate 3:** Verify full interactive flows (multi-turn, allergen trap, >₹2,000 order, live tracking, voice/Hinglish).

## Phase 4: End-to-End Eval Harness (M6)
- [ ] Build reproducible `evals/run_evals.py` running >=25 (all 40) intents end-to-end via `POST /api/eval/token` + Genie/MCP.
- [ ] Record Baseline (v1) metrics: task success %, constraint violations %, avg tool calls, latency, cost.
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
