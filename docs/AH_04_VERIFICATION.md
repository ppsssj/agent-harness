# AH-04 Verification

**Status:** results observed on 2026-12-29 on branch `feat/ah-04-workflow-controller`. Everything below ran offline with scripted fake hosts; **the controller never called a real Claude Code or Codex host.** Design: [AH_04_IMPLEMENTATION.md](AH_04_IMPLEMENTATION.md). The only real model calls of this phase were the two approved PONG pilot runs of AH-03 ([AH_03_PILOT_RESULTS.md](AH_03_PILOT_RESULTS.md)).

## Results

| Gate | Command | Result |
| --- | --- | --- |
| Unit and scenario tests, Windows (Python 3.11.9) | `python -W error::ResourceWarning -m unittest discover -s tests/python -p "test_*.py"` | **PASS**: 231 tests (`test_evidence` 53, `test_telemetry` 37, `test_cli` 11, `test_hosts` 49, `test_real_fixtures` 8, `test_workflow` 73), 0 skipped |
| Same, Linux (WSL Ubuntu 24.04, Python 3.12.3) | same with `python3` | **PASS**: 231 tests, 2 skipped (Windows-only: junction test, `.cmd` shim test) |
| Mutation check, Windows and Linux | `python tests/python/mutation_check.py` | **PASS**: 66 mutants, 66 killed, 0 survived. 22 are new in AH-04 (transition table, completion proof, commit/policy/artifact/evidence checks, approval gates, call/retry/wall/unknown-usage limits, hash chain, rollback detection, exclusive creation, lock handling, attempt ids) |
| Offline demo | `python examples/ah04/run_demo.py` | **PASS** on both OSes: the nine scenarios below behave as stated |
| Existing installer tests | `powershell -File tests/installer-tests.ps1` | **PASS**: 69 assertions (no regression) |
| AH-02 and AH-03 tests | included in the 231 | **PASS** (no AH-02/03 behaviour was weakened) |
| GitHub Actions for this branch | PR checks | see the final report; not claimed here |

One test (`cancel` while running) was found to be timing dependent: it intermittently cancelled before the first host call started, which is valid behaviour; the test now waits for the call to start. Three consecutive full runs after the fix passed on Windows.

## The nine required scenarios (automated tests; also in the demo)

| # | Scenario | Observed outcome |
| --- | --- | --- |
| 1 | Normal implement, review, verify, complete | `COMPLETED` through `IMPLEMENTING > REVIEWING > VERIFYING > COMPLETED`; 2 agent calls; completion proof recorded; a second `run` of the same id is refused; `resume` of a completed run changes nothing |
| 2 | Verification failure, bounded retry | the false PASS is caught (`OUTCOME_CONTRADICTED`); one retry whose feedback is verifier codes; the reviewer was **not** called on the failing change; completes on the second attempt (3 calls) |
| 3 | Retry budget exceeded | `FAILED` with `RETRY_BUDGET_EXHAUSTED`; 2 calls; with `maxRetries: 0`, exactly 1 call |
| 4 | Approval wait, then proceed | `APPROVAL_REQUIRED` with **0** host calls; resuming does not progress; wrong or repeated digests refused; after a grant the run completes and the approval is consumed once per call; a denial fails the run; an approval from another run cannot unlock this one; an approval gate before completion keeps `COMPLETED` unreachable until granted; real hosts without the operator's second key are `BLOCKED` |
| 5 | Process death mid-run, resume | a real subprocess hard-exits mid-call (exit 3, lock file left behind); `resume` takes over the dead owner's lock (recorded), marks the step `INTERRUPTED`, and **does not re-run the write step**: it asks for `rerun_interrupted_step` approval (0 new host calls). After approval it re-runs once, counts one retry, and completes. An interrupted reviewer step is re-run as a budgeted retry; with no retries left the run fails |
| 6 | Changed evidence, commit, artifacts, policy | a moved Git head while waiting gives `BLOCKED COMMIT_CHANGED_OR_UNKNOWN` with no call spent; an unknown head blocks when `commit.check` is `git`; a rewritten bundle gives `BLOCKED EVIDENCE_CHANGED_SINCE_LAST_CHECK`; a tampered evidence file fails the verifier (`HASH_MISMATCH`); a changed source file gives `ARTIFACT_CHANGED_SINCE_IMPLEMENTATION`; a weakened policy file gives `POLICY_CHANGED_SINCE_RUN_CREATED`; an operator-pinned policy digest that does not match refuses creation; a changed spec is refused on resume |
| 7 | Same task in several processes | with the first process holding the run, `run`, `resume`, and `approve` from other processes all return `RUN_LOCKED` (exit 5); exactly one implementer call started across both; lock released afterwards |
| 8 | Call, token, cost, time budgets | call cap exact (`maxAgentCalls: 1` allows exactly 1); token cap blocks the next call when earlier usage reached it (the first call itself was allowed to overshoot); **usage UNKNOWN blocks as `TOKEN_BUDGET_UNVERIFIABLE`/`COST_BUDGET_UNVERIFIABLE` and is not treated as 0**, with an explicit `allow` opt-out; the cost cap uses one declared source and one currency; a 1 s wall budget blocks the next call after a 1.3 s step; a blocked run does not spend another call on resume |
| 9 | Previous PASS reused | a second run in the same project whose bundle still belongs to the first run fails (`EXPECTED_RUN_ID_MISMATCH`); a PASS for another commit fails; empty or all-skipped test results do not complete (`NO_PASSING_TESTS`); no evidence at all does not complete |

Further covered: the transition table (every pair that must be forbidden, completeness, terminal states, `COMPLETED` only from `VERIFYING`, and that code cannot record `COMPLETED` without a fresh proof); ledger corruption and recovery (edited, deleted, reordered, duplicated, foreign-run lines; deleted or stale head; rollback; a torn final line; a final event missing only its newline; copying another run's directory) and that the controller never modifies a corrupt ledger; lock behaviour (exclusive, dead-owner takeover exactly once, live owner never taken over, other-host leases, unreadable lock not taken over); budget arithmetic; spec validation (including a policy inside the write scope); conditional review modes; blocking, missing, and unparseable review verdicts; host failure classes (retried non-zero exit, blocked auth and rate-limit errors, scope violation not retried); cancellation both idle and while running; CLI exit codes and refusals.

## Assumptions the tests share

- The fake host is scripted; it models statuses and output shapes, not real model behaviour. The AH-03 adapter classification it exercises was checked against real output only for two single-turn runs.
- In the sandbox and demo the "evidence" is written by the fake implementer step to imitate the project's test tooling, so the evidence files are inside the agent's recorded artifacts in most tests; the tests that need evidence outside the artifact record (6b, 6c) write it before the run.
- Timing-based tests (delays up to 4 s, a 1 s wall budget) can be fragile on a heavily loaded machine.

## Limits and what is not verified

- **No real-host workflow run.** The controller's behaviour with a real host (output timing, rate limits, long calls, real crashes mid-call) is unverified. The `host_run` approval gate is only exercised with a fake that declares itself real.
- **Token and cost caps are not exact limits** and cannot be: they are checked between calls. A single call can overshoot.
- **Approvals are not authenticated.** The approver name is unverified; anyone who can run the CLI or write the state directory as the same user can grant, forge ledger history (the hash chain is not signed), or delete locks. Approval files and the `AH_ALLOW_REAL_HOST_EXECUTION` variable are not a strong security boundary.
- **Evidence authenticity is out of scope.** A party that can write the evidence files and bundle before verification can make them consistent; the controller only detects inconsistency, change between checks, and wrong run/commit/policy identity.
- Locks rely on `O_EXCL` and process ids on one host; shared or network file systems are not supported. A lock owner on another host is only displaced by lease expiry.
- The controller does not prevent a process outside it from merging, deploying, or calling paid APIs; those gates only withhold this controller's progress.
- Windows-only timing code paths (replace retries when a reader holds a file) were hit once during development and fixed; they are not otherwise stress tested.
- Not measured, by instruction: AI productivity, token or cost savings. The demo prints control behaviour only.
