# AH-09 Practical Validation: Peephole P3A-1c, harness C against harness D

Sections 1 to 7 are the investigation and the design, **committed before the first real call of this comparison**. The outcome is in [AH_09_RESULTS.md](AH_09_RESULTS.md); nothing here is edited afterwards.

## 1. State of the earlier items

- agent-harness PR #17 (AH-08) was re-reviewed and merged as `845d1de`; the continuous integration of `main` passed. The removed lines of the diff were checked one by one: every one is replaced by a superset (new options default to the old behaviour); approvals, UNKNOWN blocking, write-scope detection, digests and the risk triggers are unchanged; a skipped check is `NOT_RUN`; an incomplete review input blocks instead of passing.
- Peephole PR #82 (wiring of the log module): the independent Claude review (one call, the AH-08 completeness gate applied first: both changed files fully included, 17,804 bytes, no truncation) returned **`BLOCKING_FINDINGS`**: a throwing injected `monotonicNow` clock is not contained. It was **reproduced** on the PR head: the job is not processed when the clock throws at the first read, and from the third read on the sandbox is allocated and never destroyed (`allocated 1, destroyed 0`) and neither `complete` nor `failWorkerJob` is called. The default clock cannot throw and nothing injects one in production today, so there is no current production impact, but it violates the PR's own promise that instrumentation must not change behaviour. **#82 is not merged and was not modified.** The finding is carried into this task (section 3, item 4).
- Because #82 is not merged, the task is based on the current Peephole `main`, `630a1764841349c79d1fc83670bbc2efbbd281f9` (which contains the log module of #81).

## 2. What the queue lease lifecycle really is in the code

| Aspect | In the code | Log it? |
| --- | --- | --- |
| Acquisition | `queue.lease(workerId, now, leaseMs)` returns a lease with `attempts`, or null | yes: attempt, `recovered = attempts > 1`, `abandon = attempts > maxAttempts` |
| Renewal | a timer every `leaseMs / 3` calls `queue.renew(...)`: `true` keeps the lease; `false` aborts the worker run; a throw goes to `onError` and aborts | yes: outcome `ok`, `lost`, `error` |
| Normal end | `queue.acknowledge(...)` after the worker returns; the boolean result is **not** inspected today | yes: `acknowledged` or `acknowledge_lost` |
| Failure end | the worker throws, the loop calls `queue.release(..., availableAt, ...)`; a rejection goes to `onError`; the worker's error is rethrown | yes: `released`, `release_lost`, `release_failed` |
| Expiry | **no state in the loop**; the queue expires leases itself; the loop sees only `renew` or `acknowledge` returning `false` | not as an event of its own |
| Reclaim | **no state in the loop**; a reclaimed job just arrives again with `attempts > 1` (`recovered`) | only as the `recovered` flag |

Nothing is logged that the loop does not observe, and no event or state is invented.

## 3. The task (identical for both groups)

Extend the log module with three events (`lease_acquired`, `lease_renewed`, `lease_finished`) and their allowlisted fields (attempt, recovered, abandon, renewOutcome, leaseOutcome), emit them from `PreviewWorkerLoop` through an optional sink, and make the logger safe against a failing clock. Write scope: `services/preview-worker/workerLoop.ts`, `services/preview-worker/workerLog.ts` and the new file `tests/previewWorkerLoopLog.test.ts`. The text is `examples/ah09/p3a1c/task.py` (5,231 characters, SHA-256 `9ba7af2ffba9c5817696f18dfb11cde91e53a63efa4b2af5c9e85d36336475db`).

Contracts that must stay (all in the task text and in the acceptance test): the queue and lease behaviour, call arguments and order, timing, validation, error propagation and `onError`; worker concurrency; authentication and access control (not touched); a failing sink or clock never changes the outcome; nothing secret, no worker id, no job content in an event; no external logging framework, no console output, no metrics exporter; no database change.

1. Item 4 of the task text (clock safety) is the finding of section 1: the same logger is shared with the worker, so this task fixes the cause for the loop and for the logger as a whole.

## 4. Frozen design of the comparison

| Item | Value |
| --- | --- |
| Start commit | Peephole `main` `630a1764841349c79d1fc83670bbc2efbbd281f9`, a fresh clone per group, `npm ci --ignore-scripts`, clean tree (the baseline run: four checks pass, acceptance 4 of 13, so "not completed") |
| Harness C | agent-harness `4b3ab7a3e8579ad8c8537bb9384c73efd8092a61`, run from its own checkout |
| Harness D | agent-harness `845d1de0113ca98d07dd2fd21a3886c01476c597` (AH-08 merged), run from its own checkout |
| Spec | one specification, identical for C and D (SHA-256 of the specification without paths and run id: `e15862778f8e964e...`, the task prompt hash `9ba7af2ffba9c581...` in both): Claude Code implementer and independent Claude Code reviewer, review mode `risk` (mandatory on `services/preview-worker/*` and on test files), context pack of four files, controller-run `prettier-fix`, the same budget keys |
| What differs is only the harness code | D adds, with its defaults, retry excerpts, cache-aware order, the review completeness gate, failure classes and the retry report; D's stream cap and fail-fast stay off in both groups |
| Model, auth, tools | Claude Code default model (recorded per call), subscription login only; tools Read, Grep, Glob, Edit, Write; no Codex; no paid API |
| Limits per group | 150,000 known tokens, 600 s, 3 agent calls (implementation, one retry, one review), 1 retry |
| Order | C first, then D, each in its own fresh clone; nothing is carried between them |
| Shared budget | the AH-09 ledger: 11 calls and 450,000 known tokens in total; at the start of this comparison it holds 5 calls and 139,668 tokens (the resumed session call is counted at its cumulative figure, a conservative over-count), leaving 6 calls and 310,332 tokens; a group's token cap is the smaller of 150,000 and what remains |
| Independent judgement | `examples/ah09/p3a1c/acceptance.test.ts` (13 tests), never shown to an agent, run on every final tree by `evaluate_clone.py` |

**Acceptance test validation (before any run):** a reference implementation (written for this purpose, not part of any group, discarded) passes the 13 tests and the existing 15 loop and log tests; eight deliberate defects are each rejected (no acquisition event, no renewal events, a lost acknowledge reported as acknowledged, a lost release reported as released, a failed release not distinguished, a clock that reaches the caller, a worker id in an event, a duplicated finish event).

**Frozen files (SHA-256 of the content with LF line ends):**

| File | SHA-256 |
| --- | --- |
| `examples/ah09/p3a1c/task.py` | `5f32df5619a0d23032bf14891aecb2a775da44fe28fc78c702098b046bcd3c93` |
| `examples/ah09/p3a1c/acceptance.test.ts` | `89420c9a9798a03877260c0a19b88951b78d74d3c47fddf2dfb178d01c418b5e` |
| `examples/ah07/experiment/prepare_group.py` | `5f8be01f61634024107e55a0ca2b83769a6deb5a7a70ba8371b283b976de6882` |
| `examples/ah07/experiment/evaluate_clone.py` | `409dab7b05f1901e7d100b4cef37164c66b6b394c9c3d813af03170e1c806ba6` |

## 5. Success definition (identical for C and D)

A group **completed the task** only if, on its final tree and as decided by the evaluator and not by any model: the changed paths lie within the write scope; `format`, `lint`, `typecheck` and the full unit suite pass through the runner and the Evidence Verifier says `VERIFIED` (bundle bound to the tree digest); the acceptance test passes 13 of 13 and the tree is identical before and after it; and the run stayed within 150,000 known tokens, 600 s and 3 calls. A run over a limit is a failure and its resources count in full. The controller's own state and the independent review verdict are reported next to it, not as part of it.

## 6. Measures and the six questions

Measured per call and per group: known tokens in the four classes (cache reads never subtracted), cost estimate and its split by class, model requests (distinct responses of the stream) and CLI executions, tool calls, prompt, pack and retry-feedback sizes in bytes, wall time by step, manual interventions, check failures and which class they were, changed files and lines, review verdict and what the reviewer was given. UNKNOWN stays UNKNOWN.

Questions, answered only from these two runs and only where the data allows: (1) did the retry excerpt reduce cache writes; (2) did a smaller prompt mean fewer tokens; (3) did the cache-aware order improve cache reuse between requests; (4) did the compression lower the quality; (5) did the recovery from a failed check cost less; (6) did the review completeness gate behave correctly. **If a group had no retry, the retry optimization is recorded as unverified for it**, and a comparison of retry cost needs a retry in both.

## 7. Rules for running, stopping and reading

One run per group; no repeat of either; a failed run is not repaired by hand and not hidden; stop at once on a usage or rate limit, an authentication problem or a login that is not a subscription login, or when the shared budget would not cover the next call (BLOCKED, reported). A run that exceeds a limit is a failure with its real cost. One run per group shows what happened, not how often: no saving rate, no statistical claim, no ranking. A cost or token comparison is read as an equal-quality comparison only if both groups pass the same criteria. Neither implementation is merged by this evaluation; a completed one may be kept as a separate Draft pull request.
