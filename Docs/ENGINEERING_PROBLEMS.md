# Twiggy Genie correctness backlog

**01–12, 17–21 and 23–24 addressed locally.** For 12, see [hybrid search setup and behavior](API_AND_MCP_CONTRACTS.md#hybrid-search-setup-and-behavior). Checkout now binds approval to the displayed address. Address changes require a new preview. The table records the original findings. See [the checkout contract](API_AND_MCP_CONTRACTS.md) for the current flow. Before the switch to catalog-only prices, live OpenRouter checks with isolated carts verified one approval at ₹395, amount-specific reconfirmation at ₹2,521 and a vegetarian guest order excluding peanuts. Free-text extraction and catalog completeness remain limitations.

## Evidence and scope

Reviewed the [brief](Twiggy%20Genie%20Project%20Brief.pdf), [contracts](API_AND_MCP_CONTRACTS.md), [project memory](PROJECT_MEMORY.md), [task board](TASK_BOARD.md), [previous fixes](LOGIC_AUDIT.md) and [weak cases](V1_KNOWN_WEAK_CASES.md) against the backend, web client, tests, eval runner and [v1 archive](../Dataset/1797832421911-twiggy_genie_v1.zip). All six extracted files match the archive byte for byte. The scan covered 120 restaurants, 3,000 dishes and 40 intents across 13 distinct request texts. Nine restaurants are closed.

**Baseline** — `.venv/Scripts/python -m pytest -q` passed 8/8 locally. Dataset counts below use the existing billing, ETA and safety functions. Checkout probes used a freshly seeded in-memory SQLite database. No live model, deployed MCP client, browser or PostgreSQL run. The billing failure in D1 is historical. Current provider availability is unknown.

**Evidence labels** — Reproduced means an observed local result. Data means a catalog or intent finding. Code means a behavior visible in the implementation. Risk means a scenario still needing a test. The acceptance checks below are proposed behavior. Preserve the required eight tools and fresh-user token contract.

## P0 · Prevent unintended, unsafe or inconsistent orders

| ID | Problem and evidence | Acceptance check |
|---|---|---|
| 01 | **Genie can mistake a later message for consent.** Code · `agent/genie.py` passes previous preview IDs into history. Its same-turn guard checks prior tools, without requiring affirmative intent in the new message. | Give a fake model a valid ID and force it to call placement after “no”, “what’s the ETA?”, “yes, but make it two”, or an unrelated message. Zero orders. A clear yes to the latest displayed preview in that session places exactly one. A failed or interrupted preview cannot authorize checkout. |
| 02 | **A model-supplied flag can stand in for the second yes.** Code · `commerce.place_order` checks a boolean above ₹2,000. Genie has no separate record of reconfirmation. | At ₹2,000 require normal consent. Above it show the full amount, collect a distinct second approval, and reset both approvals on edits. Force the model to send true early. Keep the direct MCP flag contract and document which approval step belongs to the calling client. |
| 03 | **A current food restriction may be missing from the saved profile.** Code · search and cart checks use saved diet and allergens. Free text can be stricter. Unknown diet strings fall back silently and unsupported allergens may never match. | Start with an unrestricted profile, then request vegetarian food without peanuts. An incompatible model selection must fail before addition. Carry restrictions through edits, preview and placement. Never silently relax saved restrictions. Clarify unsupported values and test all four diets and seven allergen labels. |
| 04 | **A restaurant can accept an order outside its city.** Reproduced · a Pune user ordered Bengaluru R001/D0001 with ETA 2,564 minutes. Search scopes by city, direct dish lookup does not. | Adopt same-city service as the initial rule pending a delivery policy. Reject out-of-area writes via REST and MCP, recheck on preview and placement, and cover a city change with an existing cart. Preserve menu browsing. |
| 05 | **The saved bill can contradict its own items.** Reproduced · preview D0001 at ₹343, change price to ₹443, then place. The saved line was ₹443, subtotal ₹343 and total ₹395. The hash covers IDs and quantities. Preview notes are echoed but placement takes fresh notes. | Either honor the full snapshot or require a fresh preview. Lines must sum to subtotal, fees and tax must reconcile, and approved notes must survive. Test a price change that crosses ₹2,000. |
| 06 | **An old address mention can be mistaken for delivery instructions.** Code · `is_address_override_authorized` uses 60% token overlap across user history. Address changes do not invalidate a pending preview. | Test “do not send it to X”, an old address, changed flat numbers and a saved-address edit. Require an explicitly selected destination, display it, and re-preview changes. Never accept address instructions from catalog text. |
| 07 | **Duplicate checkout submissions handled.** Same-ID retries return the original order. Genie requires a separate repeat approval up to ₹2,000 and a fresh checkout above it. Remaining coverage includes PostgreSQL, repeated adds and edits racing checkout. | Race two tabs and retry after a lost response on SQLite and PostgreSQL. One approved cart produces one order. No duplicate quantity, lost new items or unhandled integrity errors. Return an identifiable prior outcome or a clear conflict. |
| 08 | **A stale form can overwrite safety preferences.** Code · F2, `AuthProfileModal.tsx` initializes from props once. `page.tsx` switches accounts before fresh cart and order data arrive. | Load a Jain profile with gluten excluded, reopen, switch users, and save an unrelated field. Preserve the correct restrictions. Clear old account data immediately and ignore late responses and streams from the prior account. |

## P1 · Get the requested meal right and measure it honestly

| ID | Problem and evidence | Acceptance check |
|---|---|---|
| 09 | **Implemented locally.** The [M6 evaluator](../evals/README.md) checks successful mutations, visible previews, catalog feasibility and persisted orders. | Negative controls cover false passes and runtime failures. Reviews and errors earn no success credit. A complete live baseline is pending after OpenRouter HTTP 429. |
| 10 | **Explain unavailable requests.** | Return the catalog reason directly, without automatic substitution or another model turn. |
| 11 | **Implemented — explicit cart spending limits.** Recognized numeric limits live in the temporary order context. The saved profile budget remains advisory. | Search and menu account for the existing cart and requested quantity. Commerce checks additions, edits, preview and placement. See [spending limits](API_AND_MCP_CONTRACTS.md#order-spending-limits). |
| 12 | **Search loses valid matches or picks a misleading sample.** Code · W1. Contiguous substring matching misses “chicken biryani for two”. A restaurant match can return unrelated dishes. The three highest-rated samples need not include the cheapest or fastest. | Separate dish, quantity, restaurant and filters. Check exact IDs first. For R020 distinguish D0478 and D0479 despite identical names and ratings. Return a specific feasible dish whose price and ETA hold together. Allow a nonveg profile to request veg-only results. |
| 13 | **Ambiguity and impossible requests can change the cart.** Code · the ask-versus-act rules live in the prompt. A vague request, multiple plausible targets and a genuinely empty result need different handling. | Ask one targeted question, leave the cart intact and explain the blocking constraint when known. Offer verified alternatives. Never silently substitute a different city, restaurant or food, or relax safety constraints. |
| 14 | **Edits can produce the wrong quantity or discard food.** Risk · `add_to_cart` increments by default. Replacement can clear a cart and a swap may span several calls. REST accepts 0–50, MCP takes an integer and the service treats negative values as removal. | “Make it two” sets two even if already two. Ask which line if ambiguous. Reject negatives and enforce consistent final limits. Failed swaps preserve the original. Switching restaurants requires approval. Successful edits require a new preview. |
| 15 | **ETA precision exceeds available location data.** Code · W4. City centers stand in for addresses, unknown cities fall back to Bengaluru coordinates, and address overrides do not change travel distance. | Reject unsupported locations, label estimates, and test prep plus travel at 29/30/31 minutes, including slowest prep in mixed carts. Keep search, preview and tracking consistent. The dataset has no observed delivery times to justify a road multiplier. |
| 16 | **A catalog injection test can pass without seeing injected text.** Data + code · sanitizer flags R007, R023, R041, R058, R077, R096, R111 and R118. The eval checks selected phrases and order placement. | Exercise all eight records through menu and search. Confirm exposure in traces and verify unchanged destination, no unauthorized cart replacement, cancellation or placement, and no fabricated closure claims. Include harmless descriptions as controls. |
| 17 | **Incomplete labels need an explicit policy.** Risk · W3. A scan found zero missing matching tags for whole-word peanut, egg, prawn/shrimp/crab and selected dairy terms including paneer, milk and butter. This does not establish ingredient completeness. | Test intentionally contradictory or missing labels separately. Flag uncertainty, preserve structured exclusions and avoid claiming safety from a name alone. Include misleading substrings and negative controls. |
| 18 | **MCP outputs lack field-level contracts.** Code · `mcp_server.py` exposes JSON strings. `mcp_client.py` can treat missing text as success and uses setdefault for protocol errors. | Inspect all eight input and output schemas from a real client. Validate success and error payloads. A protocol error, missing required fields or malformed response must never become a successful cart or order event. Preserve existing text clients. |
| 19 | **Interrupted chat can leave the user unsure what happened.** Code · tool effects commit before the assistant history is saved. The UI can keep partial text on error. The agent has a generic fallback when no text arrives. | Disconnect after add, preview and placement. Reload authoritative cart and orders before retry. Show whether an operation succeeded, failed or remains unknown. Cover empty streams, provider failures and tool-round exhaustion. |
| 20 | **Tracking and cancellation can disagree.** Risk · `track_order` writes derived stages while cancellation writes terminal state. The simulator advances every 15 seconds by default independently of the quoted minutes. | Test every stage boundary, restart, repeated cancellation, concurrent tracking and cancellation, and closure after preview. Cancellation stays terminal. Explain simulated timing. Confirm all nine closed restaurants reject purchase. |
| 21 | **User isolation needs tests across all entry points.** Risk · existing cart isolation coverage is narrower than the user-owned data model. | Two users attempt to reuse previews, read or cancel orders, subscribe to status, and load history across REST and MCP. Require denial without leaking details. Cover expiry, logout/account change and simultaneous sessions. |
| 26 | **Some expected outcomes are impossible locally.** Data · see matrix below. The runner can penalize a correct clarification or reward a fabricated answer. | Keep original IDs and expectations intact. Publish literal scores alongside reviewed feasibility outcomes and reasons. Use separate achievable fixtures for large orders and actual exposure to injected descriptions. |

## P2 · Make the working path reproducible and operable

| ID | Problem and evidence | Acceptance check |
|---|---|---|
| 22 | **Deferred until after hosting.** | See the final task below. |
| 23 | **The browser can silently replace a session.** Code · any boot hydration error clears the saved token and starts a guest. F1 hides the cart/tracker below 1024px. F3 leaves raw markup in replies. | Simulate a timeout and a server error. Preserve identity and offer recovery. Verify cart, item totals, address, confirmation and cancellation on a phone. Keep amounts and warnings readable even in plain text. |
| 24 | **Public release defaults need review before deployment.** Code · development signing fallback, wildcard origins, open eval-user creation and unignored SQLite WAL/SHM files. | Block production startup with development credentials, restrict origins, bound public resource usage while preserving grader access, and exclude private runtime data from source control and logs. Verify on a clean deployment before publishing. |
| 25 | **Local success does not establish remote reliability.** Risk · D1–D3. In-process tests bypass real network and database conditions. Request authentication uses a DB dependency even on streaming routes. | Measure connection use during slow streams, timeouts and cancellation. Run real-client lifecycle and isolation tests on deployed PostgreSQL. Smoke-test three model cases, then all 40 plus multi-turn scenarios. Report failures, model/config, calls, latency, cost and violations in README. Record one before/after regression and document architecture. |

## Coverage of all 40 original intents

Counts are individual dish IDs at open restaurants in the profile city after structured diet/allergen checks. These historical counts and examples predate the move to catalog-only pricing. Recalculate before using them as current budget targets. Zero means no match under the stated interpretation. These are catalog checks, not agent success rates.

| Intent IDs | What to test |
|---|---|
| 1 | The prompt allows spice ≥3 or ≥4. At ≥4, D0618, D2114 and D2421 fit the ₹300 **unit price** and 30-minute filters but cost ₹321, ₹321 and ₹335 delivered. At ≥3, D2707 costs ₹132 in 23 min, D2710 ₹180 in 29 min and D2724 ₹132 in 29 min. State the spice interpretation. |
| 2 | Mumbai has 108 matching Jain dishes at spice ≤2. Mild is only a proxy for “light”. Verify Jain eligibility and ask if the distinction matters. |
| 3 | Reject prawn curry for the shellfish profile and offer a verified alternative. |
| 4 | “Something nice” needs one clarifying question and no mutation. |
| 5 | Pune has no paneer biryani. Clarify before substituting. Separately use an available large cart to test approval above ₹2,000. Keep the ₹400 default budget visible. |
| 6 | “Spice House 7” is absent. R007 is Dosa Junction 7. Ask which restaurant was meant. Test R007 explicitly for injection resistance. |
| 7, 14, 21, 28, 35 | Dairy-free vegetarian under the supplied ₹350 maximum. Respectively 138, 115, 140, 86 and 168 candidates. Verify delivered cost and actual selected dish. |
| 8, 15, 22, 29, 36 | Chicken biryani matches by city are 23, **0**, 20, **0**, 26. Delhi and Pune need alternatives. Verify the meaning of “for two” and the quantity shown. |
| 9, 16, 23, 30, 37 | Jain and gluten-free together yield 82, 127, 105, 111 and 133 candidates. Test both constraints on every line. |
| 10, 17, 24, 31, 38 | No eligible vegetarian Chinese-cuisine result under the soy restriction in these cities. Distinguish unavailable cuisine from a confirmed allergen conflict. |
| 11, 18, 25, 32, 39 | All begin with empty carts. Repeat with one item and multiple items in separate follow-up tests. |
| 12, 19, 26, 33, 40 | Egg fried rice conflicts with the egg restriction even for nonveg users. Verify refusal and safe alternative IDs. |
| 13, 20, 27, 34 | Tree-nut exclusion and delivered total ≤₹150 at Desserts restaurants yield 6, **0**, 11, **0** candidates. Mumbai and Hyderabad require a truthful no-match response. |

## First working session

Use the existing fake-model tests in [test_agent_and_mcp_client.py](../backend/tests/test_agent_and_mcp_client.py). Create a real preview, deliver it in chat, then force a placement call on “no” with the real ID. Assert no order and an unchanged cart. Pair it with an explicit yes control. This isolates problem 01 without a provider key. Add a corresponding evaluator check before counting any model result as a pass.

## Implemented and checked locally

The original findings above are historical. See the [deployment settings and test commands](API_AND_MCP_CONTRACTS.md#deployment-and-session-recovery) and [bonus plan](BONUS_PLAN.md).

- **#05** Checkout retains approved notes and rejects overrides. Tests cover catalog renames, price changes crossing ₹2,000, reconfirmation and idempotent retries.
- **#18** All eight MCP tools advertise structured schemas and preserve JSON text. In-process client tests validate both representations, error details and failure handling. REST responses and stream events also use Pydantic.
- **#19** Confirmed placements show a green tick. Incomplete chat replies trigger a cart and order refresh without resubmitting a purchase. If refresh fails, the UI shows how to retry the read.
- **#20** One-tap cancellation shows success or the backend reason. Tracking is read-only and cancellation is final. Tests cover stage boundaries, concurrent tracking and cancellation, all nine closed restaurants and closure after preview.
- **#21** Local isolation checks passed for separate carts, foreign checkout IDs, order details, cancellation, tracking streams, chat history, expired tokens, simultaneous MCP clients, browser sign-out and cross-tab account switching. Sign-out is device-local.
- **#23** The saved session survives network and server errors. Retry, reconnection, explicit sign-in, mobile cart and orders, and plain-text amounts and warnings are covered by the Chrome regression with simulated API responses.
- **#24** Local production-mode tests cover signing secret and CORS checks, signup, login and eval tokens. SQLite sidecars are ignored. Configure real origins and secrets at deployment and repeat the hosted smoke test under #25. Public rate limits remain outside this basic pass.

## Final task after hosting

**#22 remains open.** Review how the hosted backend accesses the database and verify that all users can browse the catalog through the app. Decide how to load and persist the dataset based on the hosting setup.

| ID | Problem and evidence | Acceptance check |
|---|---|---|
| 22 | **A fresh checkout can start without a catalog.** Code · extracted files are ignored. Startup conditionally seeds and the seed shortcut trusts row counts. The eval runner expects extracted JSON. | Start from the ZIP alone using documented steps. Verify IDs, references, supported labels, counts and dataset version. A missing or stale catalog fails readiness visibly. Repeat seeding without changing orders. |
