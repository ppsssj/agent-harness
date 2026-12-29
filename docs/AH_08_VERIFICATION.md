# AH-08 Verification (offline; no AI call was made)

Observed on 2026-12-29 on branch `feat/ah-08-token-optimization`, based on `main` after PR #16 (`77126dc`). Design: [AH_08_OPTIMIZATION_DESIGN.md](AH_08_OPTIMIZATION_DESIGN.md). Implementation: [AH_08_IMPLEMENTATION.md](AH_08_IMPLEMENTATION.md).

## 1. Existing work

| Item | Result |
| --- | --- |
| PR #16 | HEAD `bbb3d87`, 16 files, all CI green; the retry accumulation fix was confirmed by its test (the reviewer prompt contains the file an earlier attempt created; the guarded set keeps both files); merged as `77126dc`; `main` CI green |
| AH-07C raw data | preserved: the A, B and C usage and evaluation reports are in `examples/ah07/experiment/results/`; patches and Git bundles of the three implementations and the ledgers stay outside the repository, unchanged |
| Peephole group C result | the final tree digest `78a13bca...` equals the digest recorded by the controller and the one the evaluator computed; the four checks were run again on the committed branch (3,298 tests, acceptance 11 of 11, `VERIFIED`) and the result is Peephole draft pull request #82 (not merged) |
| Review of the whole change | the earlier independent review saw only the diff of `worker.ts`; it is **not** claimed to have covered the test file. A review input that contains the whole change (diff of `worker.ts` plus the new test file, 17,804 bytes, not truncated, SHA-256 `3831d2425cf90996...` in the run folder) is prepared and **waits for approval**; no AI review of it has been run |

## 2. New tests (`tests/python/test_adaptive.py`, 31 tests)

| Area | What is checked |
| --- | --- |
| Stream usage | a real stream sample (the AH-07C retry call, text and tool input removed) sums to the host's own final input total (43,632) and its four events count as two responses; a partial last line and repeated events change nothing; the cap monitor fires exactly at the cap |
| Stream cap on a running call | a mock host that writes a stream gradually is stopped after the response that crosses the cap, long before it would have ended; result `FAILED` with `STREAM_INPUT_TOKEN_CAP`, a `MONITOR_STOP` warning, and not retriable; no stop without a cap, without the stream, or below the cap; a cap that is not an integer of at least 1,000 is refused |
| Budgets | the cap is the remaining total budget, never below 1,000, absent when not requested, when there is no total budget, or when usage is UNKNOWN; the spec refuses the cap without the stream; the retry report is an estimate that is never flagged enforceable |
| Cost view | the class cost of a real call matches the host's estimate (0.0789538 USD); an UNKNOWN class gives no cost, never zero |
| Failure parsing | ESLint, tsc, Prettier and Vitest output is classified and located; a type error code of five digits is recognised; indentation is kept for analysis |
| Fast failure | with `failFast` the checks after a failure are `NOT_RUN` (`SKIPPED_AFTER_EARLIER_FAILURE`); without it all run; a run with a failed and a not-run required check is not `VERIFIED`; in a full workflow the run completes only in the attempt where every required check ran and passed |
| Context selection | a line range supplies only those lines and invalid ranges are refused; writable files go last and the stable prefix is byte-identical between attempts; excerpts merge overlapping spots, report incompleteness for unmapped or unreadable locations, and treat a file-level problem as complete |
| Retry context | the retry prompt holds the excerpt, the structured failure and the changed-file list but not the unrelated context file or the previous model's claim, and is smaller; without a printed location, or with a location outside the changed files, the whole pack is used and the reason is recorded; `full` keeps the old behaviour; the options are validated; the retry report does not stop a retry that fits |
| Review gate | a new file larger than the pack limit stops the run with `REVIEW_CONTEXT_INCOMPLETE` and no reviewer call; a complete input is recorded and the run completes; sensitive, truncated and over-limit parts are reported as missing |
| Modes | a spec weaker than its mode is refused at load; a sensitive path suggests `high_assurance`, unknown size is never small, a change with nothing changed is deterministic only |
| Deterministic only | `workflow checks` calls no model (`aiCalls: 0`) and reports `VERIFIED`; a failing tree gives `FAILED` and exit code 1; a wrong digest or an evidence directory inside the project is refused |

## 3. Suites and mutation check

| Gate | Result |
| --- | --- |
| Windows (Python 3.11.9), all suites, `ResourceWarning` as error | **368 tests passed** (337 before AH-08) |
| Linux (WSL, Python 3.12.3), the six affected suites | 232 tests passed, 1 skipped (platform) |
| Installer tests | 69 assertions passed |
| Mutation check | **141 of 141** mutants killed (21 new, covering excerpt completeness, the review gate, truncation reporting, fail-fast, the stream cap and its retry rule, the cap minimum, the enforceable flag, the mode floors, ordering, ranges, five-digit type errors, indentation, the digest check of the checks command and the unknown-class cost) |
| CI | see the pull request |

## 4. Quantities that were measured offline, and what they do not mean

- **Retry prompt size, proxy:** for the real lint failure of AH-07C group C (one error at one line of `worker.ts`), the new retry context is the task (3,671 bytes) plus the excerpt (1,712 bytes) plus the feedback and harness text (722 bytes), **6,105 bytes, against 35,825 bytes** in the AH-07C retry prompt. The excerpt is taken from the final file as a stand-in for the attempt's file, which was not preserved. This is a change in prompt **bytes**. It is **not** a measured token or cost saving: the model's tokens depend on the tokenizer and on the cache, and no real call was made. The estimate of a saving is in the design document and is labelled as an estimate.
- **Cost view:** for the six real calls analysed, cache write and output together are 94 to 99 percent of the estimated cost and cache reads 1 to 6 percent.
- The stream sample reconciles exactly with the host total, which is why the cap's parser is trusted for the input side.

## 4a. Not measured

Any real-model token, cost or time effect of retry excerpts, ordering, ranges, the review gate or the stream cap; whether the real CLI delivers responses to the stream promptly enough for the cap to act early; the quality of a retry that sees only an excerpt; the behaviour of `failFast` on a real project. These are the questions of the next evaluation.

## 5. Safety properties re-checked

Approvals still gate real hosts; the total budget still counts cache reads; UNKNOWN usage still blocks the next call (and a capped call stays UNKNOWN); the review `risk` triggers are unchanged and an incomplete review input blocks rather than passes; a fixer or a check that changes the tree still stops the run; the tree digest still binds the evidence; the new checks command requires an approved profile, the owner's digest and an evidence directory outside the project. No global setting, credential, license or existing evidence was changed.
