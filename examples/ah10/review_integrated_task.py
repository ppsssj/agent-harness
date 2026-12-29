"""The review request for the integrated Peephole change (PR #82 worker wiring + PR #83 lease events and clock-safe logger). Frozen before the review is run."""

EVIDENCE_TEXT = (
    "deterministic checks passed on this exact tree: prettier check, eslint, typecheck, the full unit suite (3,324 tests), the production build and the new "
    "clock/sink safety tests (14), which fail without the workerLog.ts fix; the 13-test hidden acceptance suite of P3A-1c passed on the #83 part earlier"
)

REVIEW_TASK = """You are reviewing the integration of two Peephole pull requests into one change against main (630a176). Part A (PR #82) wires the structured worker log module into PreviewJobWorker (services/preview-worker/worker.ts, tests/previewWorkerWiring.test.ts). Part B (PR #83) adds lease lifecycle events to PreviewWorkerLoop (services/preview-worker/workerLoop.ts), extends services/preview-worker/workerLog.ts and makes the logger safe against a failing or non-finite clock; tests/previewWorkerLoopLog.test.ts and tests/previewWorkerLogSafety.test.ts test it. An earlier review of part A alone found one blocking issue: a throwing injected monotonicNow clock changed worker behaviour (job not processed, sandbox never destroyed). Part B is meant to remove its cause. Nothing sets the sink or clock in production composition.

Judge the whole change on these points and report each explicitly, with file and place for every finding:
1. Is the earlier blocking issue really gone: can a throwing or non-finite clock, or a throwing or rejecting sink, change the job outcome, the persisted error, the order of control-plane calls, the cleanup callback, sandbox release, lease renew, acknowledge or release calls, or leave a promise unhandled? Check every call site of the logger in worker.ts and workerLoop.ts, not only the ones the tests exercise.
2. Behaviour preservation: with no sink, and with a healthy sink, is every queue call, argument, order, timing, validation, error propagation and onError call exactly as before? Does the loop's renewal timer, abort and finally handling still work as before?
3. Security and privacy: can any event carry a token, an environment value, the worker id, a user address, repository or plan content, a command, command output, user code or an error message or stack? Only allowlisted fields may appear.
4. Integration: do the two parts conflict or leave a gap (for example a place where worker.ts reads the clock in a way the logger fix does not cover)?
5. Test sufficiency: are there missing tests that could hide a regression? Say which are blocking and which are not.

A finding is blocking only if it is a concrete defect you can point to in the code, with a scenario. Finish with exactly one line: VERDICT: NO_BLOCKING_FINDINGS or VERDICT: BLOCKING_FINDINGS."""
