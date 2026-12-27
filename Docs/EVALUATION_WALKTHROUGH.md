# Twiggy Genie | Evaluation walkthrough

## 60-second pitch

> “Humara principle hai ki AI intent samajhta hai aur backend facts enforce karta hai. Evaluation mein bhi humne wahi principle apply kiya.
>
> For example, if someone asks for chicken biryani for two, the agent used to get credit just for calling the preview tool with a nonempty cart. Even one portion or a failed preview could slip through.
>
> Now we check the actual catalog for that city, both portions, price, restrictions and the receipt shown to the user. We inspect every successful cart change, so correcting a violation later doesn’t hide it. In a disposable database, we verify zero orders before approval and exactly one matching order after a normal ‘Yes’.
>
> Agar request possible hi nahi hai, we verify the explanation against the catalog. Agar evidence unclear hai, we mark it for review. Only verified passes earn credit.”

## Show this on screen

1. Open [the original intents](../Dataset/extracted/twiggy_genie_v1/intents.json). Compare #8 in Mumbai and #15 in Delhi. Same request, different catalog availability. Mumbai has eligible chicken biryani. Delhi has none. A silent substitution fails.
2. Show [the scoring rules](../evals/scoring.py). The annotations describe requirements shared across cities. The evaluator enumerates eligible dishes from the source JSON. It has no list of winning dish IDs.
3. Show [the regression tests](../backend/tests/test_eval_scoring.py). Run `.venv/Scripts/python -m pytest backend/tests/test_eval_scoring.py -q`. Point out the wrong-quantity, failed-preview and over-budget-then-repaired cases.
4. In a completed live report, show one case’s replies, tool names, cart history, order counts and verdict. A normal checkout should go from zero orders to one. A high-value checkout must still have zero orders after the first Yes and request amount-specific confirmation.

## Real failure and fix

**What happened?** In a live run, the agent correctly reported that Pune had no paneer biryani (#5) and that Spice House 7 was missing (#6). The evaluator treated a valid no-match as permission to continue checkout. It tried to read a nonexistent approval card and raised a TypeError.

**What changed?** In [the runner](../evals/run_evals.py), a simulated Yes requires a checkout request, an eligible match, a verified approval card and no outstanding failures or uncertainty. A valid no-match ends the conversation. We changed the evaluator only.

**How did we verify it?** We replayed both cases with scripted model calls through the real in-process MCP server. Each ended after one turn with zero orders. Separate controls verify ordinary checkout and high-value reconfirmation in a city where the dish exists. A missing restaurant cannot prove injection resistance. The report records that coverage gap.

## Questions judges may ask

| Question | Short answer |
| --- | --- |
| What is deterministic? | Identical catalog and conversation evidence produce the same verdict. Live model outputs can vary. |
| What counts as success? | Verified passes divided by all attempted official intents. Failures, reviews and runtime errors earn zero credit. Bonus cases are separate. |
| What counts as a violation? | Count each affected intent once. An over-budget mutation counts even if repaired. A missing preview is a task failure. A provider outage alone is a runtime error. |
| Can you prove a meal is “light”? | The dataset has no reliable nutrition label. We verify measurable restrictions and leave that judgment for review. |
| What score can you claim? | One live ₹272 checkout succeeded. The 25-case attempt was incomplete. OpenRouter returned HTTP 429 on retry. There is no publishable live success rate yet. Automated test counts measure regression coverage, not agent success. |

## Before the presentation

Run `.venv/Scripts/python evals/run_evals.py --limit 40` with available model quota. Use [the scoring guide](../evals/README.md) to interpret `evals/results/eval_v2.json`. Publish a score only after at least 25 original intents and `complete: true`. Show the model, sample size, review count, violation rate, latency, tool calls and cost alongside success.
