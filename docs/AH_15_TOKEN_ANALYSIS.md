# AH-15: where the 295,285 tokens of the stopped U2b call went

Source: only the stored stream log of that call (`examples/ah14/results-u2b/workflow-state/.../stdout.log`) and the ledger. No AI was called for this analysis. Script: `examples/ah15/analysis/analyze_stream.py`; data: `examples/ah15/analysis/u2b-run1-token-analysis.json`. The sum of the eight responses (295,285) equals the lower bound the harness recorded, which is the check that the reading is right.

## What is known and what is not

| Quantity | Status |
| --- | --- |
| Input side of the 8 completed responses: fresh 16 + cache read 251,850 + cache write 43,419 = **295,285** | observed (lower bound of the call) |
| Output tokens | **unknown**: the stream reports partial counts per event (the log shows 70 in total, which is not a real figure) |
| The call's final usage and cost | **UNKNOWN**: a stopped call never reports it. It is not zero and is not recorded as zero |
| The input of a 9th response, if one had begun | unknown |
| Therefore: confirmed usage | none; observed lower bound 295,285 + unknown output |

## Per response

| # | Context sent | Of it: cache read / cache write | Cumulative | What the response did |
| --- | --- | --- | --- | --- |
| 1 | 23,786 | 3,807 / 19,977 | 23,786 | Write the new module; Grep scene.ts; Grep CanvasPane.tsx |
| 2 | 28,932 | 23,784 / 5,146 | 52,718 | 4 Reads of CanvasPane.tsx |
| 3 | 34,457 | 28,930 / 5,525 | 87,175 | Read + Grep CanvasPane.tsx |
| 4 | 38,061 | 34,455 / 3,604 | 125,236 | Grep CanvasPane.tsx |
| 5 | 39,422 | 38,059 / 1,361 | 164,658 | Grep CanvasPane.tsx |
| 6 | 40,230 | 39,420 / 808 | 204,888 | 8 Edits to CanvasPane.tsx |
| 7 | 43,169 | 40,228 / 2,939 | 248,057 | Edit model.ts; Grep and Read scene.ts |
| 8 | 47,228 | 43,167 / 4,059 | **295,285** | (stopped; no tool call shown) |

## Findings

1. **The cost is the number of responses, not the size of what was read.** Every response sends the whole context again. The first context (system prompt, tool definitions, the 41 KB prompt with its 34 KB pack) is 23,786 tokens; repeated eight times it is 190,288, **64 %** of the total. Everything the model added (tool results, its own text) grew the context by only 104,997 in total, **36 %**.
2. **All the Reads and Greps together returned 34,854 characters** (13 calls, about 9,000 tokens). Not the content, but the five responses (2 to 5 and part of 1) spent on finding things: **responses 2 to 5 cost 140,872 input-side tokens, 48 % of the call**, to locate the call site and the dependencies in `CanvasPane.tsx`, which the pack covered only by three small ranges.
3. **Cache reads are 85 % of the observed tokens** (251,850) and cache writes 15 %; fresh input is negligible. The ledger convention counts cache reads in the total, which is why the number looks large next to the price; the owner's budget is in that unit, so it is the unit that matters here.
4. **Unnecessary exploration:** 13 of 23 tool calls were Read, Grep or Glob; the 9 Edits of `CanvasPane.tsx` came in one response (6) once the model had what it needed. Work on `scene.ts`, the part that remained, began in response 7.
5. **The stop and the overshoot.** After response 7 the cumulative figure was 248,057, **1,943 under the 250,000 cap**. Response 8 alone added 47,228, taking the call to 295,285: **45,285 (18.1 %) over the cap**. The guard cannot act earlier: the input of a response has been processed (and counted) by the time the stream shows it, so the overshoot of a stopped call can be as large as one response's context. With a context of 40,000 to 50,000 tokens that is the margin to plan for.
6. **Edits were kept.** The partial work (module, `CanvasPane.tsx`, `model.ts`) stayed on disk and passes the required checks and the 19 hidden tests, so the 295,285 were not wasted entirely; the expensive part was the discovery that produced the three files.

## What it means for the next call (the A plan)

- The pack must hold everything the model needs, with line numbers, so that no search is needed. The cheapest call is the one with the fewest responses: each extra response costs about 25,000 tokens at the start and more later.
- The prompt must say so: make all edits in as few responses as possible, do not search.
- Only the one file that remains is in scope. The new module, `CanvasPane.tsx` and `model.ts` exist and are verified; the task says so and does not ask for them again.
- The stream cap equals the workflow's total budget. To keep cap plus a possible overshoot inside the owner's 250,000, the workflow total is set to 200,000.
- Not claimed: that this call will fit. A model that explores anyway will again cost more. If it stops again, no further call is made.
