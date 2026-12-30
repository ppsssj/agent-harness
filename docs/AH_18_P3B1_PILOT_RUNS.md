# AH-18 Peephole P3B-1 pilot: interim record (B, C, A run; A+ not run)

One run per condition. **No statistical or general conclusion is drawn.** Read isolation is not technically guaranteed (see `AH_18_P3B1_PILOT_READY.md`); an audit with "no violation observed" is not evidence of isolation. Raw material: `C:\dev\harness-runs\ah18-p3b1\runs\<cond>\` (ledger, host logs, candidate tree); condensed records: `examples/ah18/p3b1/results/`.

## Fixed parts
Start commit `94dc11b2...`, history-clean clone, prompt = frozen `TASK_PROMPT.md` + access rules (composed SHA-256 `a6b20647...`), model `claude-sonnet-5-5` (checked in every stream), subscription login, cap 300,000 / 1,800 s per run. Harness for C: `0f8b5cc` (engine identical to the CI-passed `982621f`); B: tag `harness-baseline-b-72f19e9`. Order B, C, A, 10 minutes apart.

## Protocol deviation found: A (and therefore A+) had no shell
Condition A was specified with a shell. The stream's init event lists the tools the session really had: `Edit, Glob, Grep, Read, Write` - **no Bash**, although `--tools` and `--allowedTools` named it. The model said so itself ("no shell tool") and did not run any check. Cause not yet determined (the same host flags work for the other tools). Consequences: the A run is **not the planned condition A**; it is recorded as `A-no-shell` and is comparable with B and C only in that none of the three implementers could run commands (B and C by design). **A+ was not run**, because the same launcher would have repeated the defect. No retry was made.

## Results so far (no evaluator result yet)

| | B (baseline harness) | C (AH-18 harness) | A-no-shell (plain, no shell in fact) |
| --- | --- | --- | --- |
| Model calls | 3 (implement x2, review) | 3 (implement x2, review) | 1 session, 5 responses |
| Retries (harness) | 1 (first attempt failed `format`) | 1 (same reason) | none |
| Confirmed tokens | **138,103** | **202,593** | **88,985** |
| fresh / cache read / cache write / output | 14 / 70,008 / 51,243 / 16,838 | 20 / 138,737 / 48,113 / 15,723 | 10 / 61,718 / 18,181 / 9,076 |
| UNKNOWN calls | 0 | 0 | 0 (stream-observed input 79,909 = 10 + 61,718 + 18,181) |
| Host cost estimate (USD, not billing) | 0.380 | 0.364 | 0.170 |
| Run time (model + harness checks) | 281 s (model 182 s) | 266 s (model 170 s) | 49 s |
| Over the 300,000 cap | no | no | no |
| Final state | COMPLETED (harness checks and review) | COMPLETED | stopped by itself, checks never run |
| Audit (tool-call inputs) | VALID_NO_VIOLATION_OBSERVED, 10 calls | same, 12 calls | same, 6 calls |
| Model id seen | `claude-sonnet-5-5` | same | same |
| Files changed | `workerMetrics.ts` (280 lines), `previewWorkerMetrics.test.ts` (198) | same two (292 / 228) | same two (326 / 197) |
| Repository checks, run by me afterwards (not the evaluator) | format, lint, typecheck, full suite pass (3,332 passed, 157 skipped) | all pass (3,333 passed) | **format FAIL, typecheck FAIL**, lint pass, suite pass |
| Hidden acceptance (39) and scope check | **pending: Peephole session** | pending | pending |
| Manual interventions | 0 | 0 | 0 |

Observations (single runs): C used 64,490 more confirmed tokens (47 %) than B; its first implementer call alone cost 126,811 against 48,259 in B (5 responses with Read/Edit/Write against 2 Writes), and its retry call cost 57,477 against 71,631. Neither run needed the new caps (no stop, no warning of consequence). This is the opposite of the hoped-for direction in this one pair and is kept as it is. The cause of the difference in the first call is not analysed here; it may be model variance, since the prompt and pack were the same size (11,632 bytes).

Approved budget used: 429,681 confirmed tokens of 1,200,000. Calls: 7 model calls (B 3, C 3, A 1 session). Not run: A+.

## Setup cost (so far; UNKNOWN where not measurable)
Clone + `npm ci` 11-14 s per run; A+ gate baseline 49 s; pilot tooling (audit, launcher, gate, clone, profile, driver) written and tested in this session: time not measured separately, tokens of this coordination session UNKNOWN; task spec, 39 hidden tests, evaluator, reference: prepared by the Peephole session, cost UNKNOWN to this session. Audit tool bug found after run B (own parent directory names matched forbidden words): fixed before C; B's `record.json` keeps the wrong value in `audit`, the corrected one is `auditPostFix`.

## Hand-off for the independent evaluation (Peephole session runs `evaluate.mjs`)

| Condition | Candidate tree (evaluate this directory) | Commit in that clone | Tree hash |
| --- | --- | --- | --- |
| B | `C:\dev\harness-runs\ah18-p3b1\runs\B\wt` | `ce1eba5fe4fdc763df8412aa6002e8af6a308364` | `ce6958be0ca7cb9a2408d7e537aea730543b28a1` |
| C | `C:\dev\harness-runs\ah18-p3b1\runs\C\wt` | `f220d14b2816e154482fce275dfa83cf46ec331b` | `2fbef1c1b4ae271caf1b003bcbd610667c82b0f1` |
| A-no-shell | `C:\dev\harness-runs\ah18-p3b1\runs\A\wt` | `6b64a9885c31a0e2775110e0dca3371722f072dc` | `6567a87053d411c95fcf63fbaaa6d5d9f1c11723` |

The commit is a local snapshot made by the driver after the run (the model was told not to commit); the parent is the start commit `94dc11b`. Each clone has `node_modules` installed. Evaluation results must not be shown to any model during the pilot.

## Decision needed from the owner
1. A and A+ need a working shell. Next step proposed (not run): one diagnostic call of about 10,000 tokens (a read-only "list your tools" prompt, no task) with variants of the tool flags to find out why `Bash` is missing (candidates: the Windows shell tool name, a host setting, one of the flags copied from the harness adapter). Then A and A+ would run once each with the working flags; the earlier A run stays in the record as `A-no-shell`. Expected extra: A about 90-200k, A+ 100-250k tokens, diagnostic about 10k; the total stays inside the approved 1.2 M (429,681 used). This needs your approval because it is a re-run of A caused by the instrument, not by its outcome.
2. Or: report the pilot as B, C and A-no-shell only and mark A and A+ as not run.
