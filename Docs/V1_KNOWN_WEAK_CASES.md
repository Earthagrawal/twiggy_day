# Twiggy Genie — Post-v1 Known Weak Cases & Discussion Workbook

> **How We Use This Document:** Every known weakness, broken frontend edge case, and pending deployment gap after **v1** is listed below. As we discuss and lock each solution, we write the agreed **Decision & Solution** directly beneath that specific problem (inline, before the next item), then implement and verify it with tests.

**Current Verified Baseline (v1):**
- Backend tests: **8/8 passing** (`pytest backend/tests/ -v`, 14.17s, zero DB locks).
- Frontend production build: **passing** (`npm run build`, exit code 0).
- Tier-1 correctness & safety (`R1–R5`, `T2–T4`): **locked in code & tested**.
- Active strategy: **Concrete M1–M6 foundation first** (Bonus features deferred until core is solid).

---

## Section 1: Known Weak Logics (Backend)

### W1. Weak Search — Naive Substring Match
- **Status:** `Open — Ready for Discussion`
- **Where:** `backend/app/services/commerce.py` (`search_restaurants`, `get_menu`)
- **What Happens Today:** Search checks `q_lower in dish.name.lower()` (or restaurant name/cuisine).
- **Why It Breaks:** Multi-word natural queries like `"light jain lunch"`, `"spicy paneer bowl"`, or `"sweet dessert"` look for the exact continuous phrase inside a dish name and return **0 matches**, even when safe, valid dishes exist.
- **Impact:** High — directly causes empty-cart / wrong-item failures across the 40 eval intents and real user chat.

#### Decision & Solution (W1)
> _Pending discussion. We will lock the search ranking/matching approach here before editing `commerce.py`._

---

### W2. Cart-wide budget checks

Catalog prices are final. A ₹290 dish costs ₹290. Search and menu reserve existing cart spend and check the requested quantity. See [order spending limits](API_AND_MCP_CONTRACTS.md#order-spending-limits).

---

### W3. Dish-Name Allergen Fallback Gap
- **Status:** `Open — Ready for Discussion`
- **Where:** `backend/app/guardrails.py` (`check_allergen_compatibility`, `evaluate_dish_safety`)
- **What Happens Today:** Checks structured `dish.allergens` list plus a defensive rule for `veg_type == "egg"`.
- **Why It Breaks:** If any dish (in dataset or future hidden tests) explicitly names an allergen in its title (e.g., `"Prawn Curry"`, `"Peanut Chutney"`, `"Cashew Pulao"`, `"Paneer Tikka"`) while having an incomplete `allergens` array, it could slip past the code guardrail.
- **Impact:** High (Safety) — allergen safety is a zero-tolerance hidden-test category.

#### Decision & Solution (W3)
> _Pending discussion. We will lock the dish-name allergen keyword fallback rules (and false-positive checks like "eggplant", "butternut", "coconut") here._

---

### W4. Urban ETA Travel-Time Heuristic
- **Status:** `Open — Optional / Medium Priority`
- **Where:** `backend/app/services/commerce.py` (`estimate_travel_minutes`)
- **What Happens Today:** Uses straight-line Haversine distance with `max(5, round(dist_km * 3.5))`.
- **Why It Breaks:** Straight-line distance slightly underestimates real road distance (~1.3x urban road factor), though changing it blindly could push borderline `"arrives in 30 minutes"` intents over 30 mins.
- **Impact:** Medium — should be checked against the actual Bengaluru/Mumbai/etc. coordinates in `Dataset/` before touching.

#### Decision & Solution (W4)
> _Pending discussion. Decide whether to keep current formula for v1/v2 or calibrate against dataset ETA distribution._

---

## Section 2: Frontend Broken Edge Cases

### F1. Cart & Order Tracker Hidden on Mobile / Narrow Viewports
- **Status:** `Open — Ready for Discussion`
- **Where:** `frontend/src/app/page.tsx` (`hidden lg:block` around `<CartAndOrdersPanel />`)
- **What Happens Today:** Below `1024px` viewport width (phones, tablets, or split-screen demo windows), the entire right column disappears with no toggle button.
- **Why It Breaks:** Users or evaluators testing on a half-screen browser window cannot see their live cart, change quantities, or view the live SSE order tracker.
- **Impact:** Medium-High — breaks core visible UI requirement on narrow screens.

#### Decision & Solution (F1)
> _Pending discussion. We will lock the simplest responsive drawer / tab toggle design here._

---

### F2. Stale Profile Modal State After Async Hydration
- **Status:** `Open — Ready for Discussion`
- **Where:** `frontend/src/components/AuthProfileModal.tsx` (`useState(user?.city || ...)` lines ~31–38)
- **What Happens Today:** Form fields initialize once on first mount before `fetchProfile()` completes.
- **Why It Breaks:** When the user opens **Profile & Token**, fields can display hardcoded initial defaults instead of their actual loaded `user` profile (or stale data after switching to a new Eval Token).
- **Impact:** Medium — confusing profile/diet display when testing different guardrail profiles in the UI.

#### Decision & Solution (F2)
> _Pending discussion. Simple `useEffect` sync when `open` or `user` changes._

---

### F3. Raw Markdown Rendered Literally in Chat Bubbles
- **Status:** `Open — Ready for Discussion`
- **Where:** `frontend/src/app/page.tsx` (chat bubble rendering `msg.content` with `whitespace-pre-wrap`)
- **What Happens Today:** Genie outputs formatted text like `Reply **yes** to confirm` and `* Item 1`, which renders literally with raw `**` asterisks.
- **Why It Breaks:** Looks unpolished in live demos and makes itemized order previews harder to scan quickly.
- **Impact:** Medium — easy, safe fix without introducing `dangerouslySetInnerHTML` XSS risk.

#### Decision & Solution (F3)
> _Pending discussion. Decide between a tiny safe React bold/bullet parser vs `react-markdown`._

---

## Section 3: Deployment & Real-World Loop (Pending)

### D1. Live LLM Eval Blocked on Billing / Working API Key
- **Status:** `Blocked — User Arranging API Key`
- **Where:** `.env` (`GEMINI_API_KEY`) & `evals/run_evals.py`
- **What Happens Today:** Current `AQ.` Vertex Express key authenticates to GCP project `788684335496` (`aiplatform.googleapis.com` is now enabled), but fails with `403 BILLING_DISABLED`.
- **Why It Matters:** Offline tests mock Gemini; we cannot measure real Task Success %, Constraint Violation %, Tool Calls, Latency, or Cost across 25–40 intents until a working LLM API key is plugged in.

#### Decision & Solution (D1)
> _Pending user's API key choice (AI Studio `AIza...` key, GCP billing on `788684335496`, or switching `genie.py` to another available OpenAI-compatible provider like Groq/OpenRouter)._

---

### D2. Cloud Deployment & Neon Postgres Migration
- **Status:** `Pending — After Core Offline Fixes & Local Eval`
- **Where:** `backend/app/db.py`, `backend/scripts/seed.py`, hosting configs
- **What Happens Today:** Backend runs locally on SQLite (`WAL` mode). Postgres (`asyncpg` + `sslmode`) normalization code exists in `db.py`, but has not yet been tested against a live Neon Postgres DB or deployed to Render/Railway + Vercel.
- **Why It Matters:** Required for always-on public URL + live remote `/mcp` evaluation.

#### Decision & Solution (D2)
> _Pending discussion. Lock hosting targets (Neon + Render/Railway + Vercel) and run Postgres seed + smoke verification._

---

### D3. External Live `/mcp` Client Verification
- **Status:** `Pending — After Deployment (or Local Tunnel)`
- **Where:** `/mcp` Streamable HTTP endpoint (`backend/app/mcp_server.py`)
- **What Happens Today:** Tested programmatically via `httpx` and `TwiggyMCPClient` in `pytest`, not yet verified from an external real MCP client (Claude Desktop / Cursor / MCP Inspector) over HTTP.
- **Why It Matters:** Rubric explicitly tests `/mcp` with an external Bearer-authenticated MCP client.

#### Decision & Solution (D3)
> _Pending discussion. Run live MCP Inspector / Claude / Cursor smoke test and document exact config snippet in `README.md`._
