# AH-18 Peephole P3B-1 pilot: results of the four conditions, plus A-no-shell

> **Update:** the independent evaluation has arrived (A, A+, B, C: PASS 39/39 with all checks; A-no-shell: FAIL on format and typecheck). Rows below that say "pending" are superseded by `AH_18_FINAL_RECORD_AND_FREEZE.md`, which also states that token saving, cost saving and quality improvement are **not demonstrated**. The text below is kept unchanged.

One run per condition. **No statistical or general conclusion is drawn** from any number below. The independent evaluation (`evaluate.mjs`, hidden 39 tests, scope check) is run by the Peephole session; **no row has an evaluator result yet**. Isolation is not technically guaranteed (`AH_18_P3B1_PILOT_READY.md`); "no violation observed" in the audit is not evidence of isolation. Interim record of the first three runs: `AH_18_P3B1_PILOT_RUNS.md` (unchanged). Raw material under `C:\dev\harness-runs\ah18-p3b1\runs\`; condensed records in `examples/ah18/p3b1/results/`.

## Why A and A+ were re-run, and what was found
The first A run (`A-no-shell`, kept as it was) had no shell: this host's tool set offers **PowerShell, not Bash** (Claude Code printed "Git Bash wasn't found"); a requested `Bash` is silently dropped from the tool list. Found without a model call by reading the `init` event of four flag variants (stopped before any request): `--tools PowerShell,...` provides the shell. One diagnostic call (52,674 confirmed tokens, above the 10,000 I estimated) confirmed that PowerShell runs `node`, `npm`, `git`, and that a Stop hook with exit 2 makes the session continue (hook ran twice; the model then added the requested word). A and A+ were then run once each with PowerShell as their shell. B and C were not re-run. The hook command is `python <path>/gate.py`; hooks also run in PowerShell here.

## Results

| | **A** (plain, shell) | **A+** (plain, shell, gate) | **B** (baseline harness) | **C** (AH-18 harness) | *A-no-shell (not the planned A)* |
| --- | --- | --- | --- | --- | --- |
| Confirmed tokens | **270,895** | **219,090** | **138,103** | **202,593** | 88,985 |
| fresh / cache read / cache write / output | 20 / 234,492 / 25,371 / 11,012 | 18 / 188,404 / 20,742 / 9,926 | 14 / 70,008 / 51,243 / 16,838 | 20 / 138,737 / 48,113 / 15,723 | 10 / 61,718 / 18,181 / 9,076 |
| UNKNOWN calls | 0 | 0 | 0 | 0 | 0 |
| Host cost estimate (USD, not billing) | 0.235 | 0.201 | 0.380 | 0.364 | 0.170 |
| Run time | 233 s | 213 s | 281 s | 266 s | 49 s |
| Model calls / responses | 1 session / 10 | 1 session / 9 | 3 calls (impl x2, review) | 3 calls | 1 session / 5 |
| Retries | none (agent ran prettier itself) | gate continuations **0** of 2 | 1 (first attempt failed `format`) | 1 (same reason) | none |
| Manual interventions | 0 | 0 | 0 | 0 | 0 |
| Budget (300,000 / run) | within; stream-observed input 259,883 (87 % of the cap) | within; 209,164 | within | within | within |
| Autonomous completion | yes (all checks passed in session) | yes (hook ran, no continuation needed) | yes (controller verified) | yes | no (checks never run) |
| Model id in stream | `claude-sonnet-5-5` | same | same | same | same |
| Access audit (corrected tool) | no violation observed (12 calls) | no violation observed (13) | no violation observed (10) | no violation observed (12) | no violation observed (6) |
| Required checks, run by me afterwards (not the evaluator) | 4/4 pass; suite 3,332 passed | 4/4 pass; 3,331 | 4/4 pass; 3,332 | 4/4 pass; 3,333 | format FAIL, typecheck FAIL |
| Product / test lines | 292 / 230 | 287 / 190 | 280 / 198 | 292 / 228 | 326 / 197 |
| Hidden acceptance 39/39, scope check | **pending** | **pending** | **pending** | **pending** | pending |

Approved budget used in total: **972,340 of 1,200,000** confirmed tokens (A 270,895; A+ 219,090; B 138,103; C 202,593; A-no-shell 88,985; diagnostic 52,674; the earlier guard checks, 27,281 + at most 13,057 observed, were approved separately and are not in this sum).

**A+ gate: limit vs. success.** The gate's retry limit (2) was **not reached**: it never blocked. The stream shows the Stop hook ran (a 30-second heartbeat; its four checks take about 49 s) and did not block, which means the repository checks and the scope check passed at the moment the agent stopped. The gate wrote no log of its own on success, so "ran and passed" rests on that stream evidence and on the diagnostic, not on a gate record.

## Observations per comparison (descriptive; one run each; every difference below is within what a single re-run could change)

- **A vs A+ (effect of a verification gate):** A+ used 51,805 fewer confirmed tokens (19 %) and 20 s less time, but the gate never fired, so it cannot be what caused the difference; in both runs the agent ran prettier and the tests itself. The gate's effect is not measured by this pair; its cost (a final check of about 30-50 s) was paid once inside A+'s time.
- **B vs C (the AH-18 optimization):** C used 64,490 more confirmed tokens (47 %); 15 s less time. **No benefit of the optimization is shown; this pair points the other way.** Cause of the token difference, from the records only: both first implementer calls received the same prompt (19,591 bytes), the same context pack (identical SHA-256, 11,632 bytes, no shaping applied), and the same first context (14,658 tokens); both began with the same two Writes. B stopped there (2 responses, 48,259 tokens). C continued: it read its own test file twice and made four edits to its own test and module (5 responses, contexts 23.4k to 24.9k, 126,811 tokens). That divergence starts after identical inputs and none of the AH-18 controls was involved (no cap was close, no warning was relevant). **Cause: UNKNOWN; model variation is the most consistent explanation but is not proven.** The retry call went the other way (C 57,477 vs B 71,631). The other AH-18 controls (predicted stop, call caps, review reserve) were never exercised in this run.
- **A vs C (improved harness vs ordinary development):** C used 68,302 fewer confirmed tokens (25 %) than A, but C ran no shell and A did, A had no independent review and C did, and the host's cost estimate is lower for A (0.235 vs 0.364 USD): the harness conditions open a new session per call and paid 48-51k cache-write tokens against 21-25k for A and A+. The product-quality comparison waits for the evaluator.
- **A+ vs C (is a separate engine needed):** A+ 219,090 tokens / 213 s / 0.201 USD against C 202,593 / 266 s / 0.364 USD, both reaching passing repository checks by my own run. This pair does not show that an engine is or is not needed: C includes a review call that A+ does not have, A+ has a shell that C's implementer does not, and the B-C spread (47 %) from identical inputs is larger than this gap (7.5 %).

Not shown by this pilot: any token or cost reduction from the AH-18 engine, any quality difference between conditions (evaluator pending), any effect of the new stream controls on a long call.

## Setup and preparation cost (measured where possible, otherwise UNKNOWN)

| Item | Value |
| --- | --- |
| Clone + `npm ci` per run | 11-14 s |
| A+ gate on a clean tree | 49 s (30 s heartbeat seen) |
| Diagnostic for the shell problem | 52,674 tokens, one call, a few minutes of session time (shared by A and A+ only) |
| Audit tool bug (found after B) | fixed before C, B's value corrected in `auditPostFix` |
| Pilot tooling (launcher, gate, clone, profile, audit, driver; 11 tests) and the guard checks | written in this coordination session; wall time not recorded; tokens of this session **UNKNOWN** (not exposed to the session) |
| Task spec, 39 hidden tests, evaluator, reference | prepared by the Peephole session; **UNKNOWN** to this session; shared by all conditions |
| Harness-only setup (B/C): trusted profile, spec generator, pack entries | small scripts, no measured time; **UNKNOWN** |
| Human time | not reported to this session; UNKNOWN |

## Hand-off for the independent evaluation

The evaluator must see only the candidate trees; none of these results may be given to a model. Commits are local snapshots (parent `94dc11b2158327321056b6f2d447111f7ab3a278`), made after each run.

| Condition | Tree to evaluate | Commit | Tree hash |
| --- | --- | --- | --- |
| A | `C:\dev\harness-runs\ah18-p3b1\runs\A-shell\wt` | `79e28c830eda9d557cfc94b9a8e77f911d5fe5d7` | `c115a2b83bb440274ac2f2e4afb06a57301a4dbd` |
| A+ | `C:\dev\harness-runs\ah18-p3b1\runs\Aplus\wt` | `5b9561dddf41f5718639df13899970a5be6e701a` | `4bac5fd94c1282a3f48ccecf54fd5337723d9567` |
| B | `C:\dev\harness-runs\ah18-p3b1\runs\B\wt` | `ce1eba5fe4fdc763df8412aa6002e8af6a308364` | `ce6958be0ca7cb9a2408d7e537aea730543b28a1` |
| C | `C:\dev\harness-runs\ah18-p3b1\runs\C\wt` | `f220d14b2816e154482fce275dfa83cf46ec331b` | `2fbef1c1b4ae271caf1b003bcbd610667c82b0f1` |
| A-no-shell (separate) | `C:\dev\harness-runs\ah18-p3b1\runs\A\wt` | `6b64a9885c31a0e2775110e0dca3371722f072dc` | `6567a87053d411c95fcf63fbaaa6d5d9f1c11723` |

## Limits
Isolation not guaranteed; a shell can build paths at run time, so the audit only reads logged tool inputs. One run per condition; model variation is visible even between B and C with identical inputs. Harness engine for B: tag `harness-baseline-b-72f19e9`; for C: head `0f8b5cc` (engine identical to the CI-passed `982621f`). Cogic U4 was not run; whether to run it is the owner's decision after the evaluator results.
