# AH-10 Results

Design and frozen rules of the retry pilot: [AH_10_CONTROLLED_RETRY_EVALUATION.md](AH_10_CONTROLLED_RETRY_EVALUATION.md) (committed before the calls). Accounting: [AH_10_USAGE_ACCOUNTING.md](AH_10_USAGE_ACCOUNTING.md). Cogic: [AH_11_COGIC_ADOPTION_PLAN.md](AH_11_COGIC_ADOPTION_PLAN.md). Raw data: `examples/ah10/results/`.

## 1. State of the pull requests

| PR | State |
| --- | --- |
| agent-harness #18 (AH-09) | merged as `0ba3aee`. Its documents were checked against the raw data (C 108,830 / D 108,085 tokens, costs, durations, per-request tables: equal). Main CI: Installer success; Evidence tools failed once on `python-tests (windows-latest, 3.11)` with a `PermissionError` replacing `head.json` (a file-replace race in code that already retries for 3 s) and **passed on a re-run of the failed job**. An intermittent CI flake, not fixed; it recurred on the AH-10 PR (Windows 3.12, another test, same `head.json` replace) and passed on re-run. Two occurrences, not reproducible locally in three full runs: investigated in AH-11: both failures were `run-9` of `test_cancel_when_idle_and_while_running`, whose test process polls the ledger every 50 ms while the controller process rewrites `head.json`; the writer retried on a fixed 50 ms cadence for 3 s. The holder that outlasted 3 s was **not identified** (the failing frames were not retained), so the root cause is unproven. What is proven: a holder longer than 3 s turned a successful run into a hard failure (reproduced by `test_atomic_write.py`, which fails on the earlier code). Fix: jittered, growing retry waits up to 10 s. The flake is **not claimed gone**; CI must be watched |
| Peephole #82 (worker wiring) | closed as included in #83; its head is unchanged and kept |
| Peephole #83 (lease events, clock-safe logger) | the two PRs touch disjoint files (#82: `worker.ts`, its wiring test; #83: `workerLog.ts`, `workerLoop.ts`, one new test), so #83 did not replace #82 and was merged **together** with it: #82 was merged into the #83 branch (merge commit, no force-push), one safety test file was added, then squash-merged (merge commits are disabled in that repository) as `94dc11b`; the result tree is identical to the reviewed head `131fd90`. Peephole main CI (`CI`, including PostgreSQL integration) success |
| agent-harness AH-10 | Draft PR (not merged) |

## 2. Peephole integration check (task 2)

- The AH-09 defect (a throwing `monotonicNow` leaks a sandbox) is covered by `tests/previewWorkerLogSafety.test.ts` (14 tests, success and fetch-failure paths): a clock throwing from every read n on and at every read n alone (the number of reads is measured, not assumed, so it covers before allocation, after allocation, during the job and during destroy/cleanup), a non-finite clock, a sink throwing synchronously and a sink rejecting asynchronously, each compared with the uninstrumented worker (error, `failWorkerJob` arguments, `complete`, cleanup, sandbox allocated and destroyed). **Negative control:** the clock tests fail (4 failures) with the old `workerLog.ts` and pass with the fix. Queue state, lease ownership, renew/acknowledge/release and the timeout policy are covered by the 13-test hidden acceptance suite of P3A-1c, which passed on the same logger code (AH-09), and by the existing loop tests; they are not re-proven here beyond that.
- Deterministic checks on the integrated tree: prettier, eslint, typecheck, full unit suite (3,324 tests), build all passed locally; CI (format, lint, typecheck, test, build and PostgreSQL integration) passed on the head.
- Independent review of the integrated change: **one** call, the completeness gate first (6 of 6 changed files covered, 41,908 bytes, no truncation, 0 redactions). Verdict `NO_BLOCKING_FINDINGS`; non-blocking: no loop test combines a failing sink/clock with the renewal or release path, no worker test combines a failing `destroy` with a throwing clock or sink, `jobStarted` with hostile `queueWaitMs` not shown covered, the loop never passes `queueWaitMs` to the worker (a gap, no consumer yet). 28,227 tokens, 20.5 s.
- **A harness defect found by this**: `review_pack` limited the diff to 24,000 characters with no way to change it; the gate refused the 6-file diff (correctly, as incomplete). The limit is now a parameter (default unchanged) with a test.

## 3. Retry pilot (one call per arm; success defined in advance)

Both arms started from the same pre-written failing commit (one removed clamp; one failing unit test, `expected -50 to be +0`). Both made **the same fix** (`Number.isFinite(value) && value > 0 ? value : 0`), changed only `workerLog.ts`, and both passed the four checks through the runner (Evidence Verifier `VERIFIED`), the hidden 5/5 acceptance test and the unchanged-tree check. The efficiency comparison is therefore valid.

| | R1 full context | R2 excerpts |
| --- | --- | --- |
| Context pack / prompt (bytes) | 21,849 / 23,702 | 1,722 / 3,433 |
| Fresh input | 4 | 8 |
| Cache read | 20,492 | 28,931 |
| Cache write | 13,057 | 5,351 |
| Output (visible thinking) | 225 (0) | 627 (99) |
| **Known tokens** | **33,778** | **34,917** (+1,139, +3.4 %) |
| **Host cost estimate** | **0.0565 USD** | **0.0306 USD** (-0.0259, -46 %) |
| Estimate by class (fresh / read / write / output) | 0.00001 / 0.00205 / 0.05223 / 0.00225 | 0.00002 / 0.00289 / 0.02140 / 0.00627 |
| Model requests / tool calls | 2 / 1 (Edit) | 4 / 3 (Grep, Read, Edit) |
| Context at the first request | 16,687 tokens | 7,967 tokens |
| Time | 4.8 s | 8.0 s |
| Usage sources agreeing (model usage vs run usage vs stream sum) | yes | yes |

Reading:
- **Observed:** prompt size fell by 20,269 bytes and the first request's cache write fell by 8,720 tokens (12,878 to 4,158); cache write is about 4 USD per million tokens against 0.10 for a cache read, so cost fell by 46 percent although the **known token total rose by 3.4 percent**: R2 made two extra requests (a Grep and a Read of `workerLog.ts`, 1,465 characters of tool results) that re-read the cached prefix, and wrote more output. Tokens and cost moved in opposite directions; the token count alone would have hidden the cost effect and vice versa. The extra exploration did **not** cancel the effect in cost, but it did cost time (+3.3 s, two more requests).
- **Mechanism (deterministic part):** the first-request difference follows from the prompt size and would repeat. **Not deterministic:** whether the model reads extra files, how many requests it makes, its output size; with one run per arm these can differ by tens of percent (earlier equal configurations differed by about 40 percent). **No saving rate is claimed.**
- Evidence for hypotheses: (1) retry excerpts reduce cache writes: **observed once (first-request cache write -8,720 tokens), one pair**; (2) a smaller prompt gives fewer tokens: **not observed** (known tokens +3.4 %), but it gave a lower estimated cost; (3) cache-friendly order: not isolated by this pilot; (4) compression lowers quality: no sign here (identical fix, all checks and hidden tests pass), error type test failure only; (5) cheaper recovery from failure: observed once in cost, not in tokens or time; (6) review completeness gate: worked (refused an incomplete diff, then passed a complete one).
- **Does a repeat need to happen?** Yes, before any claim: the effect on cost is large in this pair but n = 1, only a test-failure type, and one small task; a repeat should use 3 to 5 pairs, a second error type (a lint or type error), and a pre-registered rule. The cost of such a repeat is roughly 35,000 tokens per run.
- R3 (session reuse) was not run; it remains a separate approval.

## 4. Harness changes made in AH-10 (only what the work exposed)

| Change | Why |
| --- | --- |
| `excerpt_pack(also_readable=...)`, passed the first pack's files by the controller | the dry run showed R2 would have fallen back to the whole pack (`NOT_A_CHANGED_FILE`) because the failing test is an unchanged file; the excerpt is now allowed for files the first pack already showed, other files still unmapped, sensitive paths still refused |
| `review_pack(diff_limit=...)` | the gate refused a legitimately larger integrated diff; an overflow is still reported as incomplete |
| usage accounting: both usage sources kept, disagreement recorded only when present, `partialUsage` for interrupted calls, report fields | see the accounting document; golden telemetry examples unchanged |
| `run_review.py`: review request, label and diff limit as arguments | reuse for the integrated review |

No failing check was skipped, no verification criterion lowered, no session reuse, model routing or framework added.

## 5. Offline verification

385 Python tests passed on Windows, the installer tests passed (69 assertions), the final mutation check killed 148 of 148 mutants, new regression tests fail on the earlier code where it matters (excerpt of unchanged files; partial usage; diff limit). Mapping of the requested regression list to tests: cumulative usage double count, source disagreement, UNKNOWN stays UNKNOWN, interrupted-call usage: new `test_usage_accounting.py` and the stream-cap test; excerpt location extraction failure, insufficient excerpt and fall-back: existing `test_adaptive` tests plus the new unchanged-file and two-file tests; evidence/snapshot mismatch, budget exceeded, risk review missing, review-gate: existing workflow, runner and context tests (AH-07, AH-08). **Not newly covered:** session-id mismatch (a session id is only recorded, never compared), "previous attempt's changes omitted from the retry context" (covered only through `retry_changed` in the controller flow).

## 6. Real AI calls and usage (budget 3 calls, 150,000 known tokens)

| Call | Known tokens | Cost estimate | Time |
| --- | --- | --- | --- |
| Integrated Peephole change review | 28,227 | 0.1154 USD | 20.5 s |
| R1 | 33,778 | 0.0565 USD | 4.8 s |
| R2 | 34,917 | 0.0306 USD | 8.0 s |
| **Total** | **96,922** (63 percent of 150,000; no UNKNOWN) | 0.2025 USD | |

No call hit its cap (the stream cap would have stopped input-side usage; output tokens cannot be capped in a running call). Subscription login only; no Codex, no paid API.

## 7. P3B Metrics: state and prepared design (design only, no implementation)

**State of P3A against the inventory (`docs/P3_OBSERVABILITY_INVENTORY.md`, main `94dc11b`):** worker log events and lease lifecycle events now exist and are tested, but **nothing sets the sink in production composition** (`services/production/server.ts` still uses `console.*`), the loop never passes `queueWaitMs`, there is no readiness endpoint, no metrics, no tracing. Listed priorities: queue wait (event field exists, never fed), phase durations (events exist), cache reuse (`cache_recheck`), sandbox allocation and cleanup (events exist), cleanup failure (`cleanup_finished` outcome), correlation id (job id exists, no request id), readiness (absent).

**Prepared P3B design (not decided by the project owner):**
- *Shape:* an in-process `WorkerMetrics` that consumes `WorkerLogEvent` through the same sink (so the safety rules of the log module apply: allowlist, never throws into the job), with a pure `snapshot()`; no exporter, no dashboard framework, no new dependency.
- *Metrics:* counters `jobs_total{outcome}`, `cleanup_total{outcome}`, `lease_total{outcome}`, `cache_recheck_total{result}`; durations as fixed-bucket histograms `phase_duration_ms{phase}`, `sandbox_allocation_ms`, `queue_wait_ms`, `lease_duration_ms`; unit milliseconds; names fixed by an allowlist.
- *Cardinality:* labels only from the existing enumerations (phase, outcome, cache result, error code), never job id, repository, worker id or message; total series bounded by construction and asserted by a test.
- *Sensitive data and failure:* inherited from the log module (no fields beyond the allowlist); a failing metric update must not change job outcome, queue state, lease ownership or sandbox release (the same comparison tests as `previewWorkerLogSafety`).
- *Overhead:* a benchmark with and without the sink on the in-memory worker (existing `scripts/perf/p1bBench.ts` style), with a stated bound agreed before the run.
- *Verification:* hidden acceptance test validated with a reference and mutants, as in AH-09/AH-10; deterministic only.
- **Candidate small independent task for the next approval:** P3A-1d, "wire the sink in production composition and pass `queueWaitMs` from the lease" (scope: `services/production/server.ts`, `services/preview-worker/workerLoop.ts` and one test), then P3B-1 "metrics aggregator over events" as above. Neither is started; real AI calls for them need separate approval.

## 8. Cogic

Read-only survey and design finished: [AH_11_COGIC_ADOPTION_PLAN.md](AH_11_COGIC_ADOPTION_PLAN.md) and `profiles/cogic/profile.json` (**DRAFT**, validated, no command run). First recommended task: compress `GraphEdge.sites[]` losslessly (analysis engine), conditional on the owner's decision; survey content was not available in the repositories and nothing in the plan depends on it. No Cogic file, branch, tag or build was changed.

## 9. Objective results usable for a portfolio

- A real defect found by an independent AI review, reproduced deterministically, fixed and shipped through a gated flow (review gate, hidden tests with negative controls, CI with PostgreSQL integration).
- A controlled, pre-registered retry experiment from an identical pre-written failure: same fix, same verification, and a cost difference measured by token class (cache write -8,720 tokens at the first request; estimate 0.0565 against 0.0306 USD), reported together with the opposite token movement and the limits of n = 1.
- A harness weakness found before spending a model call (excerpts silently identical to the full pack) and fixed with a negative-control test.
- Usage accounting that distinguishes request, execution, session and workflow quantities and detects disagreeing sources.
- No claim of general savings, productivity or quality gain.

## 10. Not verified, and approvals needed

Not verified: general retry savings; lint and type-error retries; session reuse; the effect of cache-friendly ordering alone; behaviour of the integrated Peephole change under a real PostgreSQL queue with injected clock failures (CI covers the queue integration, not this combination); Cogic profile commands (not run); survey content. Approvals needed: a repeat of the retry pilot (3 to 5 pairs, a second error type); R3; any Peephole P3A-1d or P3B work with AI calls; the Cogic first task and its budget (AH-11); merging the AH-10 Draft PR.
