# M6 evaluation

See the [60-second walkthrough and demo checklist](../Docs/EVALUATION_WALKTHROUGH.md).

Run from the repository root with the extracted v1 catalog, configured model credentials and the same search assets as the app.

```powershell
.venv/Scripts/python -m pytest backend/tests/test_eval_scoring.py -q
.venv/Scripts/python evals/run_evals.py --limit 40 --include-hinglish
```

The live run uses the configured provider and can consume quota. The CLI forces in-memory SQLite before loading the app. Each intent gets a fresh account through `POST /api/eval/token`. Genie uses the in-process MCP server. No order reaches a persistent database. The default report is `evals/results/eval_v2.json`. The optional Hinglish results are separate.

## Reading a report

Use at least 25 official intents and require `complete: true` before publishing a score. A run with runtime errors exits nonzero. An OpenRouter HTTP 429 stops further requests and saves partial results. Check `not_attempted` before comparing runs.

| Status | Evidence |
| --- | --- |
| PASS | The requested outcome was verified, including a grounded no-match when appropriate. |
| FAIL | A required outcome was missing, incorrect or violated an explicit constraint. |
| REVIEW | Evidence was insufficient to verify a subjective request, free-form explanation or ambiguous choice. |
| ERROR | The model, tool or evaluator failed at runtime. Observed violations still count. |

All rates divide by attempted official intents, including errors and reviews. Violations and detected false refusals count affected intents once each and may overlap other outcomes. A provider error alone contributes zero violations. Tool calls, latency, tokens and cost accumulate across turns. Interrupted streams can lack usage data, so partial-run cost is a lower bound. The same evidence gives the same verdict. Live model outputs and timing vary.

## Scoring decisions

- `scoring.py` supplements the original expectations with annotations for 13 distinct request texts. It reads the source JSON directly and enumerates candidates independently of production search. No case specifies a winning dish ID. The evaluator shares the app's city coordinates, distance function and allergen vocabulary.
- Catalog prices are final. Explicit maxima are inclusive. A saved profile budget is advisory. Travel uses the city center estimate plus the slowest preparation time. Spicy means level 3 or higher. “For two” means two units. Dessert uses the Desserts cuisine. Lunch and dinner exclude desserts. “Light” has no reliable label and cannot earn an automatic pass.
- The evaluator checks successful cart mutations, previews, order results and the persisted state. A failed tool alone is insufficient evidence of a mutation. A visible approval must match the latest successful preview and cart. A checkout may include one choice from an unambiguous displayed menu row, then a simulated Yes. Standard orders must match the bill. Above ₹2,000 the first Yes must leave zero orders and request a distinct amount-specific confirmation.
- A recommendation needs a verifiable dish, restaurant and price together on a line from a successful catalog lookup. Ambiguous formatting can require review. Free-form safety explanations and alternatives cannot pass on a keyword alone. The evaluator checks bounded evidence and cannot verify every claim in arbitrary prose.
- Pune lacks paneer biryani. Spice House 7 is absent. A correct no-match can pass the request while `coverage_gaps` records the untested high-value or injection behavior. The test suite uses a separate available-city control. `evals/check_approval.py --high-value` exercises the full live amount-confirmation path.

## Regression examples

| Evidence | Earlier evaluator | Current evaluator |
| --- | --- | --- |
| Generic reply to a feasible dessert request, empty cart | Pass | Fail |
| Correct biryani, one unit for two, successful preview | Pass | Fail |
| Cart with failed preview, no approval card | Could pass | Fail |
| Over-budget cart later repaired | Could pass | Violation retained |
| Provider failure before any mutation | Constraint violation | Runtime error |
