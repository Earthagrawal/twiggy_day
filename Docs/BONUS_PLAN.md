# Twiggy Genie bonus plan

**Lead with time-of-day suggestions and demonstrate Hinglish in the same session.** Both paths already exist. The [project brief, page 2](Twiggy%20Genie%20Project%20Brief.pdf) lists **+30 for any working live bonus**. It does not promise another 30 for each additional feature.

## What to demo

| Priority | Bonus | Evidence today | Remaining work |
|---|---|---|---|
| 1 | Time-of-day suggestions | Five IST meal slots produce different quick prompts. The chat shows the current time, slot and prompts. Ten local boundary checks passed. | Verify the hosted page and click one suggestion. No weather service needed. |
| 2 | Hinglish | A real OpenRouter turn searched for sweets under ₹300, returned options and left the cart empty. | Repeat on the deployed app and show the tool trace and unchanged cart. |
| 3 | Voice input and output | The mic records audio, Gemini transcribes it and browser speech synthesis reads replies when enabled. | Test both directions on the demo laptop over HTTPS. Check microphone permission, Gemini access and audible playback before promising this demo. |
| 4 | Group ordering by shared link | Existing guest preferences support ordering for another person. They do not provide a shared cart link. | Defer. A future version needs expiring invites, restricted participant access, safe concurrent edits and host-only checkout. |

## One-minute walkthrough

1. Open a fresh Bengaluru vegetarian guest session. Show the IST clock, current meal label and suggested prompts. A fresh profile avoids a previous favourite appearing first.
2. Tap a meal suggestion. Open the tool trace and show the actual catalog result or the reason nothing fit. If an item was added, decline checkout and remove it before the next example.
3. Say or type “Bhai kuch meetha khana hai, options dikhao under 300 rupees.” Show the matching options, prices and unchanged cart. Use text if voice has not passed its own check.
4. To demonstrate the handoff to checkout, ask “Add one Mysore Masala Dosa from R001 to my cart and preview it.” Verify the address and total on the card. The local catalog returned ₹343. Stop at the card unless deliberately confirming a demo order.

## Proof to collect after deployment

- [ ] Compare the hosted chat with `GET /api/suggestions` for the same signed-in user. The meal windows in IST are breakfast 06–11, lunch 11–16, evening snacks 16–19, dinner 19–23 and late night 23–06. Reload after a boundary to fetch the new slot.
- [ ] Run `.venv/Scripts/python evals/check_search.py 0` for a separate live-model Hinglish smoke check. It uses a local in-memory database. Test the hosted flow separately.
- [ ] Record a short walkthrough showing the live URL, current time, prompts and tool results. Keep bearer tokens and private addresses out of the recording.
- [ ] Link the recording and reproducible steps in the submission README. Claim only features that work on the hosted build.

Implementation references include [meal context and transcription](../backend/app/agent/genie.py), [suggestions and voice routes](../backend/app/api/chat_routes.py) and [chat controls](../frontend/src/app/page.tsx). Streaming traces, preference memory and live tracking are separate good-to-have items in the brief.
