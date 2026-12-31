# Twiggy Genie — Post-v1 Known Weak Cases & Discussion Workbook

> **How We Use This Document:** Every known weakness, broken frontend edge case, and pending deployment gap after **v1** is listed below. As we discuss and lock each solution, we write the agreed **Decision & Solution** directly beneath that specific problem (inline, before the next item), then implement and verify it with tests.

**Current Verified Baseline:**
- Backend tests: **157/157 passing** (`.venv\Scripts\python.exe -m pytest backend/tests/ -q`, 69.13s).
- Frontend TypeScript check & production build: **passing**.
- Core correctness, safety & hybrid search (`W1–W3`, `F1–F3`, `D1–D2`): **implemented and verified**.
- Remaining follow-up: external `/mcp` client smoke check (`D3`) and full 40-intent live benchmark.

---

## Section 1: Known Weak Logics (Backend)

### W1. Weak Search — Naive Substring Match
- **Status:** `Resolved — Implemented & Tested`
- **Where:** `backend/app/services/search.py`, `backend/app/services/commerce.py` (`search_restaurants`)

#### Decision & Solution (W1)
> Replaced substring matching with hybrid lexical + MiniLM ONNX semantic search (`services/search.py`), wired into `commerce.search_restaurants()`, with optional `meal_slot` filtering and ranking. Covered by `test_ranked_catalog_and_filters` and `test_semantic_search_real_catalog`.

---

### W2. Cart-wide budget checks

Catalog prices are final. A ₹290 dish costs ₹290. Search and menu reserve existing cart spend and check the requested quantity. See [order spending limits](API_AND_MCP_CONTRACTS.md#order-spending-limits).

---

### W3. Dish-Name Allergen Fallback Gap
- **Status:** `Resolved — Implemented & Tested`
- **Where:** `backend/app/guardrails.py` (`check_allergen_compatibility`, `evaluate_dish_safety`)

#### Decision & Solution (W3)
> Added word-boundary `ALLERGEN_ALIASES` regex matching on `dish_name` alongside structured `dish.allergens` and `veg_type == "egg"` fallback. Covered by `test_dish_name_allergen_evidence` and `test_missing_shellfish_tag_in_catalog`.

---

### W4. Urban ETA Travel-Time Heuristic
- **Status:** `By Design — v1 Scope`
- **Where:** `backend/app/services/commerce.py` (`estimate_travel_minutes`)

#### Decision & Solution (W4)
> Kept deterministic city-center Haversine + `max(5, round(dist_km * 3.5))` + `max(prep_minutes)` so search, preview and tracking stay consistent with zero external Maps API dependency; road-network calibration is out of scope for v1.

---

## Section 2: Frontend Broken Edge Cases

### F1. Cart & Order Tracker Hidden on Mobile / Narrow Viewports
- **Status:** `Resolved — Implemented`
- **Where:** `frontend/src/app/page.tsx`

#### Decision & Solution (F1)
> Added a responsive `lg:hidden` toggle bar (`panelOpen`) so narrow/mobile viewports switch cleanly between chat and the live cart/order tracker without hiding controls. Covered by `frontend/tests/recovery.cjs`.

---

### F2. Stale Profile Modal State After Async Hydration
- **Status:** `Resolved — Implemented`
- **Where:** `frontend/src/components/AuthProfileModal.tsx`

#### Decision & Solution (F2)
> `AuthProfileModal` remounts `<ProfileDialog key={props.user?.id} ... />` whenever opened or when the signed-in user changes, preventing stale defaults or cross-account form state.

---

### F3. Raw Markdown Rendered Literally in Chat Bubbles
- **Status:** `Resolved — Implemented`
- **Where:** `frontend/src/app/page.tsx` (`plainReply`)

#### Decision & Solution (F3)
> Added `plainReply()` to strip markdown headings/emphasis/backticks and render clean `•` bullets safely without introducing `dangerouslySetInnerHTML`.

---

## Section 3: Deployment & Real-World Loop

### D1. Live LLM API Key Configuration
- **Status:** `Resolved Locally`
- **Where:** `.env`, `backend/app/config.py`, `backend/app/agent/genie.py`

#### Decision & Solution (D1)
> Active top `GEMINI_API_KEY` works without billing using `GEMINI_USE_VERTEXAI=false` and `GEMINI_MODEL=gemini-3.5-flash-lite` (verified live on text, tool calling, audio and streaming). Full 40-intent benchmark remains queued after earlier OpenRouter free-tier HTTP 429 limits.

---

### D2. Cloud Deployment & PostgreSQL Migration
- **Status:** `Resolved — Deployed & Seeded`
- **Where:** `Dockerfile`, `.dockerignore`, `backend/app/db.py`, Railway

#### Decision & Solution (D2)
> Railway PostgreSQL is deployed and seeded (120 restaurants, 3,000 dishes verified), root `Dockerfile` + `.dockerignore` are pushed, and the live frontend runs at `https://frontend-production-f0e696b9.up.railway.app/`.

---

### D3. External Live `/mcp` Client Verification
- **Status:** `Follow-Up Check`
- **Where:** `/mcp` Streamable HTTP endpoint (`backend/app/mcp_server.py`)

#### Decision & Solution (D3)
> All eight typed MCP tools and Bearer auth pass in-process SDK v2 client tests (`test_mcp_endpoint_requires_bearer_and_lists_8_tools`, `test_every_mcp_contract_and_approved_notes`). Running a quick smoke session from MCP Inspector or Claude Desktop against the hosted `/mcp` URL is the final external check.
