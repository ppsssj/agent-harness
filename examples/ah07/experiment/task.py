"""Fixed definition of the AH-07C comparison task (P3A-1b), shared by all three groups. Nothing here calls an AI."""

SCOPE = ["services/preview-worker/worker.ts", "tests/previewWorkerWiring.test.ts"]
CONTEXT_FILES = ["services/preview-worker/worker.ts", "services/preview-worker/workerLog.ts", "services/preview-worker/fakeAdapters.ts",
                 "tests/previewWorker.test.ts"]
CHECKS = ("format", "lint", "typecheck", "unit-tests")

TASK_TEXT = """Task P3A-1b: connect the structured log module (services/preview-worker/workerLog.ts, already in the repository) to PreviewJobWorker. Modify services/preview-worker/worker.ts and create the new file tests/previewWorkerWiring.test.ts. Do not modify, move or delete any other file.

Contract:
1. PreviewJobWorkerOptions gains two optional fields: log?: (event: WorkerLogEvent) => void and monotonicNow?: () => number (a monotonic millisecond clock; the default of the logger is performance.now()). PreviewJobRunOptions gains the optional field queueWaitMs?: number.
2. In run(), once controlPlane.startWorkerJob has returned true, create the logger with createWorkerJobLogger(queued.jobId, { sink: this.options.log, now: this.options.monotonicNow }). When options.log is not given nothing is emitted and the behaviour is exactly what it is today.
3. Events, in the order they occur:
- job_started: right after startWorkerJob succeeded, passing the run option queueWaitMs.
- cache_recheck: around controlPlane.completeFromCache, result "reused" when it returned true and "miss" otherwise. When reused, emit job_completed (duration since the job started) and nothing after it: no sandbox, so no sandbox_allocated and no cleanup_finished.
- If the job is no longer active and run() returns early, emit nothing more.
- sandbox_allocated: after sandbox.allocate resolved, with the duration of the allocation.
- phase_finished for every phase that actually runs: fetch (archive fetch plus its validation), install (only when plan.installCommand), build (only when plan.buildCommand), publish (output resolve, validate and publish). Outcome "ok" when the phase finished, "failed" when it threw; a failed phase emits its event before job_failed.
- job_completed after controlPlane.complete succeeded, with the duration since the job started.
- job_failed in the catch path, right before failWorkerJob is called, with exactly the error code that is passed to failWorkerJob (the timeout, abort and phase mapping stays as it is).
- cleanup_finished only when a workspace was allocated, after workspace.destroy() settled: outcome ok or failed and the duration of the destroy. If destroy throws, the same error must still propagate exactly as today and the cleanup callback must still run.
4. Do not change error mapping, cancellation polling, timeouts, the order of control-plane calls, cache policy, concurrency, or any exported signature other than the optional additions above. No new dependency, no console output, no exporter, no readiness endpoint.
5. Pass nothing but the allowed arguments to the logger: never a message, a repository, a plan, a requester or an error object.
6. Write tests/previewWorkerWiring.test.ts in Vitest, in the style of tests/previewWorker.test.ts and with the fake adapters, covering: success with install and build; a package-free plan; cache reuse; a fetch failure; a sandbox allocation failure; a destroy failure; a throwing sink and a rejecting sink leave the outcome unchanged; no log option leaves behaviour unchanged; durations from an injected clock; queueWaitMs passes through; the events never contain repository, plan, requester or error text.

Project facts: TypeScript strict with noUncheckedIndexedAccess (indexed access may be undefined); ESLint recommended rules (for example no throw inside finally is flagged by no-unsafe-finally); Prettier style: no semicolons, double quotes, trailing commas, 2-space indent. The checks (format, lint, typecheck, the full unit suite) are run for you afterwards by ordinary programs; you cannot run them yourself. Reply with two short lines: the files you changed and any contract decision you made."""
