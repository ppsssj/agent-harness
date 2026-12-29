"""Fixed definition of the AH-10 controlled retry pilot. Both arms start from the same pre-written failing commit. Nothing here calls an AI."""

SCOPE = ["services/preview-worker/workerLog.ts"]
CONTEXT_FILES = ["services/preview-worker/workerLog.ts", "services/preview-worker/workerLoop.ts", "tests/previewWorkerLog.test.ts", "services/preview-api/ports.ts"]
CHECKS = ("format", "lint", "typecheck", "unit-tests")
ACCEPTANCE_TESTS = 5
ACCEPTANCE_FILE = "zzAcceptanceAH10.test.ts"
TASK_ID = "ah10-retry-clamp"
RUN_PREFIX = "ah10"
MAX_AGENT_CALLS = 1
DEFECT_OLD = "return Number.isFinite(value) ? Math.max(0, value) : 0"
DEFECT_NEW = "return Number.isFinite(value) ? value : 0"
DEFECT_FILE = "services/preview-worker/workerLog.ts"

# The text of the original task, as the implementer saw it before its first attempt failed.
TASK_TEXT = """Task: in services/preview-worker/workerLog.ts the duration of every log event that has a durationMs must be an integer number of milliseconds and never negative, also when the injected clock goes backwards or returns a value that is not finite (then the duration is 0). You may modify only services/preview-worker/workerLog.ts. Do not modify, move or delete any other file, in particular no test. TypeScript strict; Prettier style: no semicolons, double quotes, trailing commas, 2-space indent. The checks (format, lint, typecheck, the full unit suite) are run for you by ordinary programs; you cannot run them yourself. Reply with one short line: what you changed."""
