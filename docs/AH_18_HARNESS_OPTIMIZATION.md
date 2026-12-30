# AH-18: harness optimization (token budget control, context packs) and the comparison design

Branch `feat/ah-18-harness-optimization`, own worktree `C:\dev\harness-opt`. No product code (Cogic, Peephole) touched. No AI call made in this stage.

## Baseline (condition B), frozen

| Item | Value |
| --- | --- |
| Commit | `72f19e9` (main after PR #28); local tag `harness-baseline-b-72f19e9` (not pushed) |
| Tests at the baseline | 419 run, OK, 4 skipped (Python 3.11.9, Windows) |
| Earlier records | AH-10..17 docs, `examples/ah*/results*`, FAILED run records: untouched |
| Already existing, not rebuilt | range entries `path#La-Lb`, stable-first order, retry excerpts, diff-centred review pack, stream input cap, `partialUsage` lower bound, usage report, preflight, no-retry rules |

## Evidence the changes answer (from `AH_15_TOKEN_ANALYSIS.md`, recorded stream of the stopped AH-14 call)

- 295,285 observed input-side tokens against a 250,000 cap: 45,285 (18 %) over, because the guard acts after the crossing response has been paid.
- 64 % of it was the first context re-sent 8 times; responses 2-5 (searching for call sites) were 48 %.
- The stopped call reported no usage (UNKNOWN); the partial work on disk was valid.

## What was built (all opt-in; defaults reproduce B)

| Area | Change | Field |
| --- | --- | --- |
| Per-call vs workflow budget | stream cap = min(remaining total - reserve, remaining step cap, per-call cap) | `budget.perCallMaxTokens`, `reserveTokens`, `stepMaxTokens` (now also a stream cap) |
| Pre-stop on prediction | stop when completed total + last response's context > cap (contexts only grow) | `budget.streamStopMode: "predicted"` |
| UNKNOWN | observed lower bound of unknown calls counts toward blocking (`TOKEN_BUDGET_EXHAUSTED_BY_OBSERVED_LOWER_BOUND`) and reduces the next cap; never added to the known total, never zero | automatic |
| Large-pack warning | `context_warning` ledger event before the call: estimated first-response context, cap, responses that fit, max overshoot; optional refusal `CONTEXT_TOO_LARGE_FOR_BUDGET` | `budget.maxContextShare`, `contextOverheadTokens` |
| Context pack | `path#sym=Name` resolves to the declaration's line range (whole file if not found); overlapping/adjacent ranges merged; ranges inside a whole-file entry dropped; `estimatedTokens` in the manifest and the `context_pack` event | `context.optimize` |
| Resume | `contextpack.resume_pack(...)`: changed files with size, lines, SHA-256, diff size, "already done, do not redo", remaining work; no file text | library function (no CLI yet) |

Not claimed: a guaranteed token ceiling. The host gives no way to stop before a response; "predicted" mode removes most of the overshoot in the AH-15 replay (stops at 248,057, under 250,000) but can stop a call that was about to finish (edits stay on disk). Token estimates are bytes/4 plus an overhead guess (12,000, observed ~13k once); they are labelled estimates. Output tokens remain unusable mid-stream.

## Verification so far (no AI)

- Full suite: 443+ tests OK (419 baseline + 24 new in `tests/python/test_optimization.py`), including the AH-15 numbers replayed (completed mode overshoots by 45,285; predicted mode stops at response 7), exact boundaries, UNKNOWN handling, pack dedup with "every asked line appears once", unsafe paths still refused after shaping, resume pack.
- Defect injection: 9 deliberate defects in the new code, all caught after two tests were added for the first two survivors (boundary `> cap + 1`, adjacent-range merge).
- Not yet: Linux (the GitHub matrix runs ubuntu and windows on 3.11/3.12), the existing mutation check, a real streaming stop with `claude`.

## Comparison design (A = plain Claude Code, B = baseline above, C = this branch) - not yet run

- Fixed for all runs: model and effort, user task prompt, start commit, requirements, independent acceptance tests (written and validated against injected defects before any run), environment, total token cap and wall limit. Harness-generated context, review and retry instructions belong to the condition.
- Each run: fresh session, own worktree from the start commit, nothing shared. Subscription authentication only; no Codex, no paid API.
- Metrics: input/output/cache tokens (UNKNOWN reported as UNKNOWN with the observed lower bound), wall time, success, acceptance pass rate, manual interventions, retries, budget overshoot, setup and verification-preparation cost.
- Order: pre-registered rotation A, B, C per task (rotated across tasks); cache effects recorded, not removed; a run is excluded only for infrastructure failure outside the harness (host outage, auth), and every exclusion is listed with its reason. Unfavourable results are kept.
- Tasks: real unfinished work in Cogic and Peephole; the owner names them. The real-development record and the controlled comparison are reported separately.
- **Needs owner approval before any AI call:** number of runs, per-run and total token budget, which tasks.
