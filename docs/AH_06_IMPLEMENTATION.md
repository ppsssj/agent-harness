# AH-06 Implementation: Independent Verification Runner

**Status:** implemented and tested offline (fixtures and scripted fake hosts). The real-workflow pilot and its result are recorded in [AH_06_VERIFICATION.md](AH_06_VERIFICATION.md). Peephole application: [AH_06_PEEPHOLE_RUNBOOK.md](AH_06_PEEPHOLE_RUNBOOK.md). Builds on AH-02 (verifier), AH-03 (host adapters), AH-04 (controller), AH-05 (profiles).

Python 3.11+ standard library only. No new framework, dashboard, or global setting; LICENSE untouched.

## 1. What changed

Before AH-06 the controller verified a bundle that already existed and ran no project commands, so in demos the "test tooling" was imitated by a fake agent step. Now the controller can run the project's verification commands **itself, with ordinary programs, between the implementation and the review**, and write the evidence from what those programs actually did.

```text
plan (AI) -> implement (AI) -> [runner: project commands -> evidence + bundle]
          -> independent review (AI, only if the checks already pass) -> Evidence Verifier -> completion decision (code)
```

No model result decides whether tests passed. An agent's statement such as "all tests pass" is never read by any check.

## 2. Components

| Piece | File | Role |
| --- | --- | --- |
| Command contract in profiles | `tools/agent_harness/runner.py` (`validate_commands`), `profile.py` | `commands.allowedExecutables` (bare names) and `commands.verify[]` entries: `id`, `argv`, `cwd`, `timeoutSeconds`, `produces` (`test-results` or `check`), `parser` (`exit-code`, `unittest`, `vitest`), `heavy`, `platforms`. Every required check in the policy must have a command |
| Runner | `runner.py` (`run_checks`) | executes the commands and writes evidence, hashes, and a bundle |
| Controller step | `workflow/controller.py` (`run_checks`, in the `REVIEWING` state) | loads the pinned profile, gates heavy commands, runs the runner, records `checks_started` / `checks_finished`, uses the runner's bundle for verification |
| Spec | `workflow/spec.py` | optional `checks {profile, profileDigest, outputRoot}`; optional `hosts {role: claude\|codex\|fake}` so the implementer and the reviewer can use different hosts |
| Plan hand-over | controller | the planner's text is stored (`plan_recorded`) and appended to the implementer prompt as guidance only; it is never evidence |

## 3. What the runner does

1. **Commands come only from the profile**, which must be `APPROVED` and equal to the SHA-256 digest the project owner put in the spec. An agent can neither add a command nor change one; the spec names no command.
2. **Validation before running anything:** `argv` is a list of non-empty strings without NUL or newlines; `argv[0]` must be on the profile's allowlist and is resolved to a real executable (`python` means the interpreter that runs agent-harness, not whatever an agent put on `PATH`); the working directory must resolve (symlinks followed) to a directory inside the project; on Windows `.cmd` shims, characters that `cmd.exe` would re-interpret are refused; the evidence directory must not exist and must not be inside the project.
3. **Execution:** no shell; minimal environment (the AH-03 allowlist, no credentials, plus `PYTHONDONTWRITEBYTECODE=1` so a stale bytecode file can never make old code pass); per-command timeout and a run-wide time budget; whole process tree killed on timeout or cancellation; output bounded (8 MiB) with secrets redacted in the logs.
4. **Results:** start and end time, exit code, duration, timeout, truncation, and parsed test counts per command. Status is decided by code from the exit code **and** the parsed output together:

| Situation | Status |
| --- | --- |
| exit 0, tests passed >= 1, none failed | `PASS` |
| exit non-zero, or any failed test | `FAIL` (`NONZERO_EXIT`, `TESTS_FAILED`, `EXIT_CODE_CONTRADICTS_OUTPUT` when exit code and output disagree) |
| timeout, spawn failure, output truncated, output not parseable | `FAIL` |
| zero tests ran, or all skipped (even with exit 0, or exit 5 from Python 3.12) | `NOT_RUN` (`NO_TESTS_RAN`) |
| heavy command without a recorded approval, wrong platform, executable missing, time budget used up | `NOT_RUN` with the reason |

5. **Evidence:** per command the logs, a run record (argv, cwd, exit code, times, status, reasons), and for test commands an `ah.test-results.v1` file bound to the run id and commit it was given; every file's SHA-256 is in the bundle. The bundle states one `check` claim per command, one `tests` claim per test result, and an `outcome` claim that is `PASS` only if every command passed.
6. **The Evidence Verifier then runs on that bundle** with the profile's policy and the controller's own run id and commit. `NOT_RUN` and `FAIL` stay distinct: a required check that was not run gives `INSUFFICIENT_EVIDENCE`, a failed one gives `FAILED`.

## 4. Controller behaviour

- The checks run at the start of `REVIEWING`, after each implementation attempt (so after a retry the checks run again). A crash during the checks leaves an unfinished `checks` step; on resume the run goes through `INTERRUPTED` back to `REVIEWING` and the checks are run again in a new `attempt-N` directory (earlier directories are never reused; an existing directory makes the run `BLOCKED` with `OUTPUT_EXISTS`).
- Heavy commands need a recorded `heavy_host_test` approval per command and per execution. Without it they are `NOT_RUN`, and the run waits in `APPROVAL_REQUIRED`.
- The checks count against the wall-time budget (not against the agent-call budget). Cancellation stops the running command and ends the run as `FAILED` (`CANCELLED_BY_USER`).
- The bundle's hash is recorded when the checks finish; if the bundle changed before verification the run is `BLOCKED` (`EVIDENCE_CHANGED_SINCE_CHECKS_RAN`). A changed profile (digest) is `BLOCKED`; the policy digest is pinned as before.
- The reviewer is still only called when the verifier already accepts the change, so no model call is spent on a change that fails its own tests.

## 5. Separation: enforced, detected, and not enforced

| Property | Level |
| --- | --- |
| The commands and the policy cannot be chosen by the agent through the spec or the profile argument | **Enforced by code**: commands exist only in the digest-pinned, approved profile; the spec loader refuses a profile path or evidence directory inside the project; `check-spec` (AH-05) refuses write scopes that overlap the profile's protected paths |
| Evidence is written by the runner, not by an agent; an agent-written `bundle.json` or evidence file anywhere is never read | **Enforced by code** (the controller only reads the bundle named in its own `checks_finished` record) |
| The agent cannot write the profile, policy, evidence directory, or controller state | **Not enforced by the operating system.** The tooling places them outside the project and refuses inputs that point inside it, and the adapter reports writes outside the write scope after the run (**detection, not prevention; nothing is reverted**). A process with the agent's own permissions that can reach those directories could still change them; the owner must set directory permissions (for example a separate user, read-only mounts, or ACLs). Hash pinning of the profile and policy, and bundle-hash recording, then turn such a change into a `BLOCKED` run instead of a silent pass |
| The agent cannot edit the tests it is judged by | **Detected only if** the tests are outside its write scope and the profile lists them as protected; a write outside the scope fails the run after the fact |
| The commands run code that lives in the project | **Not isolated.** Tests are programs; they run with the user's permissions in the project directory (no sandbox, no network control). A change that makes the tests or the code under test malicious is a review problem, not something the runner can contain. Heavy and host-affecting commands need approvals, which are not authentication |
| The test suite itself is meaningful | **Not verified**: the runner knows that a command exited 0 and printed N passed tests, not that the tests are good |
| Previous results cannot be reused | **Enforced**: evidence directories are per run and per attempt and never reused; the verifier binds every file to the run id and commit; the controller re-reads nothing from an earlier attempt |

## 6. Limits

- Parsers cover Python `unittest` and Vitest summaries plus exit-code-only checks; other tools need a new parser or are exit-code-only (which cannot detect "ran zero tests").
- Commands run one after another on the local machine; no remote or container execution, no network or filesystem isolation.
- A command that ignores termination signals could outlive its timeout on platforms where process-tree termination fails; the runner reports the timeout either way.
- Output beyond 8 MiB is truncated and counted as a failure; secrets are redacted by pattern only.
- The profile format is project-owned; an owner who approves a weak profile gets weak verification.
