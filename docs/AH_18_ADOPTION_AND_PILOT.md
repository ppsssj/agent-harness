# AH-18: adoption (Cogic, Peephole) and the pilot comparison plan

Status: adoption material ready; **the pilot is NOT approved and NOT run**. Real AI calls: none so far in AH-18.

## 1. Adopting the optimized harness

| Item | Value |
| --- | --- |
| Harness commit | the head of the PR `feat/ah-18-harness-optimization` (Draft PR #30) at hand-off; the hand-off message names the SHA. Baseline: tag `harness-baseline-b-72f19e9` |
| Checkout | `git worktree add ../harness-opt <SHA>` (a separate checkout; never edit the baseline checkout) |
| Spec generator | `python examples/ah18/make_spec.py --condition C --product cogic\|peephole --project ROOT --sha SHA --task-id ID --run-id ID --prompt-file F --scope GLOB... --context ENTRY... --checks-profile P --checks-digest D --checks-output DIR --out spec.json` |
| Run | unchanged: `python tools/ah.py workflow run --spec spec.json` (see `docs/AH_06_PEEPHOLE_RUNBOOK.md` and the AH-15 scripts for the approval flow) |
| Dry look before a call | `python tools/ah.py context plan --project ROOT --files <entries> --optimize` prints the shaped entries, bytes and the estimated tokens; no model call |
| Resume helper | `python tools/ah.py context resume --project ROOT --changed <paths> --remaining "<text>"` prints a resume paragraph (file list + hashes, no file text). **Not wired into the workflow controller:** paste it into the next task prompt by hand. Automatic resume is not claimed |
| Turn the features on | budget: `"v2": true` plus any of `streamStopMode`, `reserveTokens`, `perCallMaxTokens`, `maxContextShare`; context: `"optimize": true`; entries `path#sym=Name` or `path#La-Lb`. `enforceStreamInput` and `claudeStream` must stay true |
| Go back | drop those fields (or use `--condition B`) or check out the baseline tag. With every new field off the budget decisions equal the baseline (`test_baseline_equivalence.py`, 1,080 cases) |

### Values (starting points from recorded runs, not tuned on the comparison tasks)

| | Cogic | Peephole | Evidence |
| --- | --- | --- | --- |
| total tokens | 250,000 | 250,000 | owner's unit in AH-14/15; AH-15 used 85,827, AH-09/10 calls 28k-109k |
| reserveTokens (kept for the review) | 30,000 | 40,000 | review 13,366 (Cogic AH-15); 28,227 (Peephole AH-10) plus margin |
| perCallMaxTokens | 160,000 | 160,000 | implementation calls: 72k (AH-15), 91-109k (AH-09); the stopped AH-14 call passed 295k |
| streamStopMode | predicted | predicted | AH-15 replay: completed mode overshot by 45,285, predicted stopped at 248,057 |
| maxContextShare | 0.25 | 0.25 | first context 23.8k (Cogic), 15.8k (Peephole) against a cap of about 160-220k; refuses a call whose first response alone would take a quarter |
| maxAgentCalls / retries | 3 / 1 | 4 / 1 | same in B and C |

### Known constraints

- No exact token ceiling; the guard sees only completed responses. Output tokens are not capped mid-call. Estimates are bytes/4 + 12,000 and are labelled estimates.
- Predicted mode can stop a call that was about to finish (edits stay on disk; the call is recorded UNKNOWN with its observed lower bound, and the next call is blocked by the normal UNKNOWN rule unless `onUnknownUsage` is `allow`).
- A missing `#sym=` falls back to the whole file: the pack grows (the size is recorded in the `context_pack` event as `shaping[].wholeFileBytes`). Symbol search is a heuristic (declaration keyword + brace/indent end); for anything else use `#La-Lb`.
- Shaping removes only duplicate coverage (property-tested over 200 random range sets); it cannot know whether the lines requested are the ones the task needs. Choose the ranges from the task.
- Verified so far offline only: unit tests, a replay of one recorded real Claude stream, the AH-15 numbers. **No new real model run exists for these features.**

## 2. Pilot: two tasks x three conditions = 6 runs (proposal, needs the owner's approval)

### Tasks (not final; the product sessions decide)

| Project | Task | State |
| --- | --- | --- |
| Cogic | U4: "AGGREGATED RELATIONS" Inspector shows props per usage site (plan in `AH_17_Q3_U3_REACT_FLOW.md` section 5) | a product session has a branch `feat/cogic-u4-prep`; **this session did not read it**. Needs from the owner: the start commit before any U4 implementation, and that no U4 answer is visible to the runs |
| Peephole | P3B-1: pure `WorkerMetrics` aggregator over `WorkerLogEvent` (design in `AH_10_RESULTS.md` section 7) | not in the Peephole repo; the design is ours and "not decided by the project owner". Needs: owner's go and the start commit (main was `94dc11b` when read) |

Before any run, per task (no AI): the task prompt, a hidden independent acceptance test validated with a reference and with injected defects (as in AH-09/AH-14), the start commit, the context entries. This preparation time is recorded as setup cost.

### Conditions and fixed parameters

A plain Claude Code (`claude -p`, same prompt, same tools and write scope, no pack, no review, no retry; the same total token cap enforced from outside by the stream monitor, which is a host difference and is recorded). B baseline tag. C branch head with `make_spec.py --condition C`. Identical across conditions: model and effort, user prompt, start commit, independent acceptance, environment, total cap 250,000, wall limit 1,200 s, subscription login only, no Codex, no paid API. B and C specs differ only in the AH-18 fields (checked by a test). Each run: new session, own worktree from the start commit, nothing shared.

### Expected cost (estimates from recorded runs, not guarantees)

| Condition | Model calls | Tokens per run (expected / hard cap) | Time per run |
| --- | --- | --- | --- |
| A | 1 session (many responses), no review | 60,000-130,000 / 250,000 | 3-10 min |
| B | 2 (implement, review), up to 3 with one retry | 85,000-150,000 / 250,000 (a stopped call can pass the cap by one response) | 5-15 min |
| C | 2, up to 3 | same range; the aim is less, not assumed | 5-15 min |
| **Pilot total** | 6 runs, 10-16 calls | about 0.6-0.9 M expected; **1.5 M hard cap** (6 x 250,000) | about 1.5-2.5 h plus setup |

Optional guard check (separate approval): **1 call**, a scratch repository with a read-only prompt and `perCallMaxTokens` 40,000 in predicted mode; expected 2-3 responses, about 40,000-60,000 tokens, hard cap 80,000. It answers one question only: does the real stream stop at the predicted point and leave a UNKNOWN record with a lower bound.

### Measurement
Per call: fresh input, cache read, cache write, output (ledger, `usage_report`), UNKNOWN reported as UNKNOWN with its observed lower bound; wall time; responses and tool calls (trace); acceptance pass rate (hidden test), required checks, autonomous completion (no manual step), manual interventions, retries, stops, budget overshoot (observed lower bound minus the cap), pack size and estimated tokens, setup and verification-preparation time. Setup cost is reported next to the run cost, not folded into it.

### Pre-registered rules
- Order (rotated so that no condition is always first or last): Cogic A, B, C; Peephole B, C, A. Cache effects are recorded (cache read/write split), not removed. Runs start at least 10 minutes apart.
- Success = hidden acceptance 100 % and required checks pass, within the cap, with no manual step. Fewer tokens without success is NOT a success. Compare tokens only among successes; report failures with the same detail.
- Exclusion only for infrastructure failure outside the harness before the first response (authentication, outage); the exclusion and its reason are listed, one re-run at most. A run that fails for any other reason, including a harness stop, stays in the results.
- Early stop: any run that reaches its hard cap, 1,200 s, or a host policy violation ends; a stop is recorded as a stop, not retried by hand.
- n = 1 per cell: the pilot shows whether the setup works and gives magnitudes; it supports no statistical claim. Real development records and this controlled comparison are reported separately.

### Approval requested
1. The two tasks (or replacements) and their start commits. 2. 6 runs, 10-16 calls, hard cap 250,000 per run (1.5 M total). 3. Optionally the 1-call guard check. Nothing is called before that.
