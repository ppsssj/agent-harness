"""Fixed definition of the AH-09 comparison task (P3A-1c: lease lifecycle events), shared by both groups. Nothing here calls an AI."""

SCOPE = ["services/preview-worker/workerLoop.ts", "services/preview-worker/workerLog.ts", "tests/previewWorkerLoopLog.test.ts"]
CONTEXT_FILES = ["services/preview-api/ports.ts", "services/preview-worker/workerLog.ts", "tests/previewWorkerLoop.test.ts", "services/preview-worker/workerLoop.ts"]
CHECKS = ("format", "lint", "typecheck", "unit-tests")
ACCEPTANCE_TESTS = 13
ACCEPTANCE_FILE = "zzAcceptanceP3A1c.test.ts"
TASK_ID = "p3a-1c-lease-events"
RUN_PREFIX = "p3a-1c"
MAX_AGENT_CALLS = 3

TASK_TEXT = """Task P3A-1c: add structured lease-lifecycle log events to PreviewWorkerLoop (services/preview-worker/workerLoop.ts) using the existing log module (services/preview-worker/workerLog.ts), and make that module safe against a failing clock. You may modify services/preview-worker/workerLoop.ts and services/preview-worker/workerLog.ts and create the new file tests/previewWorkerLoopLog.test.ts. Do not modify, move or delete any other file; in particular change no queue port, no SQL and no existing test.

What exists today (do not assume more): the loop leases a job (the lease carries attempts), renews the lease every leaseMs/3 (renew returns false when the lease is lost, and may throw), runs the worker with recovered = attempts > 1 and abandon = attempts > maxAttempts, then acknowledges (acknowledge returns a boolean) or, when the worker throws, releases with a retry delay (release returns a boolean and may reject). The loop has no separate "expired" or "reclaimed" state: a lost lease is only seen as renew returning false or acknowledge/release returning false. Log exactly what is observable and invent no state.

Contract for services/preview-worker/workerLog.ts (existing events and fields keep their shape and meaning):
1. WorkerLogEventName gains "lease_acquired", "lease_renewed" and "lease_finished". Add the exported unions WorkerLogRenewOutcome = "ok" | "lost" | "error" and WorkerLogLeaseOutcome = "acknowledged" | "acknowledge_lost" | "released" | "release_lost" | "release_failed".
2. WorkerLogEvent gains the optional fields attempt (a positive safe integer), recovered (boolean), abandon (boolean), renewOutcome and leaseOutcome. Nothing else may be added to an event.
3. The logger returned by createWorkerJobLogger gains leaseAcquired(attempt, recovered, abandon), leaseRenewed(outcome, attempt) and leaseFinished(outcome, startedAt, attempt). Each emits one event and returns it. leaseAcquired sets attempt, recovered and abandon; leaseRenewed sets renewOutcome and attempt; leaseFinished sets leaseOutcome, attempt and durationMs (integer milliseconds from startedAt, never negative). An attempt that is not a positive safe integer is left out of the event instead of being logged.
4. Clock safety: no logger method and not now() may ever throw because of the injected clock. If the clock throws or returns a number that is not finite, now() returns the last finite value it returned (0 before any), and durationMs is a non-negative integer computed from such values. A sink that throws or returns a rejected promise stays swallowed as before.

Contract for services/preview-worker/workerLoop.ts:
5. PreviewWorkerLoopOptions gains the optional log?: (event: WorkerLogEvent) => void and monotonicNow?: () => number. With no log option nothing is emitted and behaviour is exactly what it is today.
6. For every lease the loop obtains, create a logger with createWorkerJobLogger(lease.job.jobId, { sink: options.log, now: options.monotonicNow }), so that the events share the job id as correlation id with the worker's own events. Emit lease_acquired (attempt = lease.attempts, recovered, abandon, exactly the values passed to the worker) before the worker runs. When the queue returns no lease emit nothing.
7. Emit one lease_renewed per renewal attempt: renewOutcome "ok" when renew returned true, "lost" when it returned false, "error" when it threw (onError and the abort behave exactly as today).
8. Emit exactly one lease_finished per lease, with durationMs measured from the lease: after acknowledge, "acknowledged" if it returned true and "acknowledge_lost" if false; on the failure path, after release, "released" if it returned true, "release_lost" if false and "release_failed" if it rejected (onError still receives that rejection and the worker's error is still thrown to the caller).
9. Do not change queue calls, their arguments or order, timing, validation, error propagation, onError calls, concurrency, retry delay or any exported signature other than the optional additions. Pass the logger nothing but the allowed arguments: never the worker id, a job, a repository, a plan or an error. No console output, no new dependency, no exporter or metric, no database change.
10. Write tests/previewWorkerLoopLog.test.ts (Vitest, in the style of tests/previewWorkerLoop.test.ts, with a fake queue): each event on the success path and on the failure path; the recovered and abandon flags; lost and failed release; lost acknowledge; renewal ok, lost and error; no lease and no log option emit nothing and change nothing; a throwing sink, a rejecting sink and a throwing clock change nothing; durations come from the injected clock; events carry only allowlisted fields and no worker id or job content.

Project facts: TypeScript strict with noUncheckedIndexedAccess (indexed access may be undefined); ESLint recommended rules (for example a throw inside finally is flagged by no-unsafe-finally); Prettier style: no semicolons, double quotes, trailing commas, 2-space indent. The checks (format, lint, typecheck, the full unit suite) are run for you afterwards by ordinary programs; you cannot run them yourself. Reply with two short lines: the files you changed and any contract decision you made."""
