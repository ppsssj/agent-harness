# AH-06 Verification and Pilot Result

Results observed on 2026-12-29 on branch `feat/ah-06-independent-verification-runner` (based on `main` after PR #11). Design: [AH_06_IMPLEMENTATION.md](AH_06_IMPLEMENTATION.md). Peephole readiness: [AH_06_PEEPHOLE_RUNBOOK.md](AH_06_PEEPHOLE_RUNBOOK.md).

## 1. Offline verification (no AI call)

| Gate | Result |
| --- | --- |
| Unit and scenario tests, Windows (Python 3.11.9) | **PASS**: 295 tests (new: `test_runner` 38) with `ResourceWarning` treated as an error |
| Unit tests, Linux (WSL Ubuntu, Python 3.12.3) | **PASS** after one fix (below); the final full Linux run is recorded in the PR checks |
| Mutation check | see the final report: the first full run killed 92 of 92 mutants; it was repeated after the pilot-time changes |
| Existing installer tests | **PASS**: 69 assertions |
| Earlier suites (AH-02 to AH-05) | unchanged and passing |

New scenarios (all with lightweight isolated fixtures: a tiny Python project and the standard `unittest` runner):

| Requested scenario | Result |
| --- | --- |
| Normal passing tests | runner `PASS`; verifier `VERIFIED`; run `COMPLETED`; evidence outside the project |
| Failing tests | runner `FAIL`; verifier `FAILED` (`REQUIRED_CHECK_FAILED`); one bounded retry; ends `FAILED` when the code stays wrong |
| Tests not run | zero tests, all skipped, or no test files: `NOT_RUN` (`NO_TESTS_RAN`), never `PASS` and never `FAIL`; verifier `INSUFFICIENT_EVIDENCE` |
| Exit code manipulation and false success claims | exit 1 with an "OK" summary, exit 0 with a "FAILED (failures=2)" summary, and unparseable "all good" output are all `FAIL`; an agent that writes `bundle.json` or evidence files into the project, or announces "all tests pass", changes nothing because only the runner's own evidence is read |
| Reuse of earlier evidence | evidence directories are per run and attempt and never reused (an existing directory blocks the run); evidence from another run is rejected by hash and run-id checks |
| Policy change | a changed profile (digest) or a weakened policy file blocks the run (`BLOCKED`); a DRAFT profile or a wrong owner digest refuses creation |
| Command outside the allowed range | the spec cannot name a command; profile commands must use allowlisted bare executables, forbid shell strings, newlines, NUL, absolute or escaping working directories, symlinked directories leaving the project; the profile or evidence directory inside the project is refused |
| Timeout and cancellation | timeout is `FAIL` (`TIMEOUT`) and returns promptly with the process tree killed; cancellation during the checks ends the run `FAILED` (`CANCELLED_BY_USER`) |
| Crash and resume | a process killed during the checks leaves an unfinished step; resume goes through `INTERRUPTED`, reruns the checks in a new attempt directory, and completes |
| Mixing evidence from different executions | a result file copied from another run fails with `HASH_MISMATCH` / `RUN_ID_MISMATCH`; a bundle edited after the checks ran is `BLOCKED` (`EVIDENCE_CHANGED_SINCE_CHECKS_RAN`); a test file the agent edited is a write outside its scope (detected after the fact) |
| Heavy commands | not run without a recorded `heavy_host_test` approval; platform-limited commands are `NOT_RUN` on other platforms |

Defects found while building and fixed:

1. **A stale bytecode file could make old code pass**: rewriting a source file with the same size in the same second left a stale `.pyc` in use and a "fixed" program still failed (a flaky retry test). The runner now sets `PYTHONDONTWRITEBYTECODE=1` for the commands it runs.
2. **Python 3.12 prints `NO TESTS RAN`** (exit 5) instead of `OK` for an empty suite, which the first parser treated as unparseable output (`FAIL`) instead of `NOT_RUN`. Found by the Linux run; fixed and tested.
3. An output directory that existed without its `evidence` subdirectory was reused; now any existing directory is refused.

## 2. Real workflow pilot (one run)

**Preconditions checked before running (all offline):** both CLIs logged in with subscription logins (`claude.ai`, ChatGPT), no API-key variable in the environment, no user-level hooks, adapter preflights passed, disposable fixture in a temporary directory with the profile, evidence directory, and ledger outside the project, `profile check-spec` clean, 295 offline tests, installer tests, and the first full mutation run passing. No paid API was used.

**Approved limits (as set in the spec):** 4 agent calls including retries, 1 retry, 600 s wall time (120 s per call), 150,000 tokens, 0.50 USD estimated cost, subscription logins only. The token and cost limits are checked between calls, not live; unknown usage is never counted as zero.

**Fixture:** a three-line Python function `mean()` with a seeded bug (divides by `n + 1`, accepts empty input) and four `unittest` tests in a one-commit Git repository. Planner and implementer: Claude Code; independent reviewer: Codex (read-only sandbox); checks: `python -m unittest` run by the runner from the approved profile.

**What happened (ledger of 39 events):**

| Step | Result |
| --- | --- |
| Plan (Claude, read-only) | succeeded; 5-line plan stored as guidance |
| Implement (Claude, edit/write inside `src/**`) | succeeded; changed only `src/stats.py` (divisor fixed, `ValueError` on empty input) |
| Independent checks (the runner) | `unittest`: exit 0, 4 tests passed, 0 failed; evidence bundle with SHA-256s written outside the project; precheck verdict `VERIFIED` |
| Review (Codex) | succeeded technically but answered `UNABLE_TO_REVIEW`: the model reported that access to `src/stats.py` was denied, so it could not judge the code. The controller does not treat that as approval and stopped (`BLOCKED`, `REVIEW_UNAVAILABLE`) |
| Fix during the run | the reviewer prompt now also carries a unified diff computed by the controller from Git, so a review does not depend on the host being able to read files (tested offline; the implementer's own statements are still never included) |
| Resume for a 4th call | refused by the controller before any call: **`COST_BUDGET_UNVERIFIABLE`**. Codex reports no cost estimate, the spec sets a cost cap with unknown usage set to block, and the rule is that unknown cost is not counted as zero. The limits were not changed to get past it |
| Final state | **`BLOCKED`**. The run never reached the final verification or `COMPLETED`. **The pilot did not complete a task** |

| Measure | Value |
| --- | --- |
| AI calls | 3 (planner, implementer, reviewer); 0 retries; the 4th was blocked before starting |
| Tokens (as reported by the hosts) | planner 12,161 in (incl. 9,022 cache read) + 385 out; implementer 21,279 in (incl. 17,626 cache read) + 582 out; reviewer 50,515 in (incl. 43,165 cached) + 166 out. Total known **85,088** (83,955 in, 1,133 out); limit 150,000 |
| Cost | Claude host estimates 0.0173 + 0.0222 = **0.0395 USD** (client-side estimates, not billing); Codex: **UNKNOWN**; billed cost and subscription usage: **UNKNOWN** |
| Wall time in steps | 30.4 s of 600 s (planner 6.6 s, implementer 7.1 s, reviewer 16.6 s, checks the rest) |
| Models | Claude: `claude-sonnet-5-5`; Codex: model not reported (UNKNOWN) |
| Independent verification evidence | one bundle, `attempt-1`: 4 evidence files (stdout log, stderr log, run record, test results) with SHA-256s, bound to run id `ah06-pilot-1` and the fixture commit |
| Approvals | 2 recorded (`host_run` for each host), granted by the assistant running `workflow approve` on the owner's chat approval of one pilot run; this is not authentication |
| Manual interventions | 6 commands: 1 initial run, 2 approvals, 3 resumes (after each approval, and the last one, which the controller refused); plus 1 code change during the run (the reviewer diff), which is a deviation from a pure no-touch run |

**Reading the result.** What the pilot shows: the controller, the runner, and the verifier carried a real Claude plan and edit through independent test execution and evidence creation without any model deciding the test outcome; the review gate and the budget rules stopped the run when the review could not be done and when a cost cap could not be verified. What it does not show: a completed run; that the diff-based review works with Codex (never tried: the 4th call was blocked); anything about productivity or cost saving. The two causes of the block are findings, not failures of the safeguards: the Codex read-only sandbox denied file access on this Windows setup (cause not established; the adapter passes `--ignore-user-config`, which may drop a Windows sandbox setting, but that is unverified), and a cost cap cannot be enforced for a host that reports no cost. A repeat would need a decision to relax one of them (for example no cost cap, or `onUnknownUsage: allow` with only call, time, and token limits).

## 3. Limits of this verification

- The pilot is one run of one tiny task; it proves nothing about reliability or about the Peephole project.
- The offline fixtures use Python `unittest`; the Vitest parser is covered by unit tests and the earlier real transcripts, not by running Vitest.
- Process-tree cleanup and cancellation were tested with Python child processes only.
- The profile, evidence, and state separation is by path validation and digest pinning; **operating-system permissions were not changed or tested**, and the runner executes project code with the user's own permissions (no sandbox).
- A mid-pilot change was made (the reviewer diff); it is tested offline but its behaviour with the real Codex reviewer is unobserved.
- The 6-manual-intervention count includes the owner-approved approvals recorded by the assistant.
