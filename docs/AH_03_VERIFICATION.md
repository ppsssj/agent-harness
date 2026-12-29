# AH-03 Verification

**Status:** results observed on 2026-12-29 on branch `feat/ah-03-host-adapters`. **The only real model calls are the two approved PONG pilot runs; see [AH_03_PILOT_RESULTS.md](AH_03_PILOT_RESULTS.md).** Everything in the tables below was run offline. Design and behaviour: [AH_03_IMPLEMENTATION.md](AH_03_IMPLEMENTATION.md). Host facts: [AH_03_HOST_CAPABILITIES.md](AH_03_HOST_CAPABILITIES.md).

## Phase 1: state of PR #7 and #8, and the AH-02 review

| Item | Observed |
| --- | --- |
| PR #7 (AH-01) | open, draft, base `main`, head `c9d3337`, docs only (5 files, +657/-0), mergeable, checks: GitGuardian, `windows-powershell`, `windows-pwsh` pass |
| PR #8 (AH-02) | open, draft, base `feat/ah-01-architecture-investigation`, head `753469b` (52 files, +4597/-0), mergeable, checks: all four `python-tests` cells (ubuntu/windows x Python 3.11/3.12), `windows-powershell`, `windows-pwsh`, GitGuardian pass |
| Contract versus code | Re-read against `tools/agent_harness/evidence.py`, `safepath.py`, `telemetry.py`, `cli.py`. Exit codes, verdict precedence, path rules (including both separators, symlinks, reparse points, single read), `UNKNOWN` handling, running totals not summed, Codex cached input subtracted once, duplicate recordId rejected: **match** |
| Fuzzing | 4,000 mutated bundles and 4,000 mutated/truncated telemetry inputs (throwaway script outside the repository): no crash; every telemetry record kept `UNKNOWN <=> null` and non-negative integers |
| **Finding F1 (meaningful)** | Default policy: `PASS` outcome claim with **zero** evidence returned `VERIFIED`, exit 0. Not caught by AH-02 tests. Fixed on this branch (commit `bb75688`), not in PR #8 |
| Finding F2 (minor) | An unexpected exception would exit 1, indistinguishable from `FAILED`. Fuzzing found no crash, but the fix (exit 70) is included |
| Residual, documented | Unreferenced evidence is not cross-checked unless a claim references it; `PASS` claims consider only `test-results` evidence with role `current` |

Because F1 exists in PR #8 as it stands, **PR #8 should not be merged as-is before the owner decides how to take the fix** (see report). Nothing was merged, retargeted, or pushed to #7 or #8 by this work.

## Test results

| Gate | Command | Result |
| --- | --- | --- |
| Python unit tests, Windows (3.11.9) | `python -W error::ResourceWarning -m unittest discover -s tests/python -p "test_*.py"` | **PASS**: 147 tests (`test_evidence` 50, `test_telemetry` 37, `test_cli` 11, `test_hosts` 49), 0 skipped; `ResourceWarning` treated as an error |
| Python unit tests, Linux (WSL Ubuntu, 3.12.3) | same with `python3` | **PASS**: 147 tests, 2 skipped (Windows junction test, Windows `.cmd` shim test) |
| Mutation check, Windows and Linux | `python tests/python/mutation_check.py` | **PASS**: 40 mutants, 40 killed, 0 survived (AH-02's 23 plus 17 for adapters, process safety, and the completion gate) |
| AH-02 tests preserved | the 94 AH-02 tests plus 4 new (F1, F2) | **PASS** (included in the 147) |
| Existing installer tests | `powershell -File tests/installer-tests.ps1` | **PASS**: 69 assertions, same as before, with the new skill directory present |
| AH-02 demo | `python examples/ah02/run_demo.py` | **PASS** (same verdicts) |
| `git diff --check` | on the final staged tree | see the final report |
| GitHub Actions for this branch | PR checks | see the final report; not claimed here |

## Adapter and process behaviour covered (all offline)

Test doubles: `FakeAdapter` (no process) and `mock_host.py`, a small Python script used as the "executable" so the real adapters' process code, environment handling, redaction, and tree cleanup are exercised. It is not Claude Code or Codex and says nothing about their real output.

| Requirement | Test result |
| --- | --- |
| Normal run and structured result (Claude and Codex shapes) | PASS: session id, model, telemetry record, redacted text |
| Non-zero exit | PASS: `FAILED`, never success, for both flavours |
| Invalid JSON, empty output, no result event, truncated final line, started turn without completion, `turn.failed` | PASS: `INVALID_OUTPUT` or `FAILED`; never `SUCCEEDED` |
| `is_error` true or missing | PASS: `FAILED` |
| Output over the size cap | PASS: truncated, flagged, never `SUCCEEDED`; log file bounded |
| Timeout | PASS: `TIMED_OUT`, within a bounded time, the **grandchild process is dead afterwards** (checked by pid on Windows and Linux) |
| Cancellation | PASS: `CANCELLED`, grandchild dead |
| Unsupported model option | PASS: `UNSUPPORTED`, host never spawned |
| Tool restriction Codex cannot enforce; web tool | PASS: `UNSUPPORTED` unless `host_limited_ok`; Codex implementer without shell is `UNSUPPORTED`, not silently widened |
| Authentication errors | PASS: output hints give `AUTH_ERROR`; preflight failures (`NOT_LOGGED_IN`, `AUTH_NOT_SUBSCRIPTION`, `USER_HOOKS_PRESENT`) give `BLOCKED` with no spawn; API-key logins rejected for both hosts |
| Real adapter without approval; API-key policy | PASS: `BLOCKED` (`APPROVAL_REQUIRED`, `API_KEY_EXECUTION_FORBIDDEN`), no spawn |
| Missing telemetry | PASS: fields `UNKNOWN`/null, never 0; success is not invented or revoked |
| Credential leakage | PASS: token shapes and key=value secrets are absent from stdout/stderr logs, result JSON, and structured text; `OPENAI_API_KEY`/`ANTHROPIC_API_KEY` set in the parent never reach the child (checked in the child); numeric usage fields are not mistaken for secrets |
| Read-only role writes; same-size rewrite; implementer outside scope | PASS: `READ_ONLY_VIOLATION` / `WRITE_OUTSIDE_SCOPE`, run downgraded to `FAILED`; tree too large for a snapshot is `BLOCKED` |
| Duplicate execution of the same task/role/run | PASS: `BLOCKED` |
| Windows `.cmd` shim with an unsafe argument | PASS: `BLOCKED` before spawn (Windows only) |
| Real host refused from the CLI without the explicit switch | PASS: exit 5 for both `claude` and `codex`, no process started |
| Completion gate | PASS: a failing, insufficient, missing, other-run, wrong-schema, or forged verifier result keeps the task `NOT_COMPLETE` even with a `NO_BLOCKING_FINDINGS` review and successful host runs; review missing/blocking/invalid also blocks; `COMPLETE` only with a genuine `VERIFIED` result |
| Reviewer independence | PASS: `build_reviewer_prompt` rejects implementer claims |

## Real-output verification

Superseded in part by the pilot: the flags listed in the plan were accepted by both hosts, the real output normalizes, and the adapters classify it as success (one run each). Two real-output differences were found and handled (`cache_write_input_tokens` for Codex, `thinkingTokens` for Claude Code). The rows marked not verified below remain not verified except where the pilot results say otherwise.

### Original assessment before the pilot

| Question | Status |
| --- | --- |
| Do the flags used exist in the installed CLIs? | Verified against local help of Claude Code 2.1.330 and Codex 0.177.4 (and the documentation) |
| Is the subscription login detectable without a model call? | Yes: `claude auth status --json` and `codex login status` ran successfully; both preflights returned `ok` on this machine |
| Does real output match the synthetic fixtures? | **Not verified.** Requires the pilot, which needs approval |
| Do the isolation flags work as intended (`--tools ""`, `--ignore-user-config` on Windows, stdin prompt)? | **Not verified live** |
| Token field meanings beyond the documentation (Codex input includes cached; per-turn increments) | **Inferred, unverified** |
| Plan-limit effect of headless runs | **UNKNOWN** |

## Closeout notes (added after the original run)

- The AH-02 follow-up fixes (F1 PASS without evidence, F2 exit 70, F3 empty or all-skipped test results, `policyDigest`) were applied to the AH-02 branch (PR #8) and merged into this branch with an ordinary merge commit; no history was rewritten. At that point this branch had 158 tests and 43 mutants, all passing; the numbers in the table above are from before the pilot and F3.
- GitGuardian reports 2 findings on this PR. They are invented placeholder strings (`abcdefghij...` patterns, names containing `should-not-leak`) in `tests/python/test_hosts.py` at commit `9a8a65f`, used to test the redactor. They were rebuilt at runtime in the next commit, so HEAD contains no matching literal, but the earlier commit remains in the PR history. They are false positives and need the false-positive handling in the GitGuardian dashboard; the check was not bypassed and no history was rewritten.

## Limits

- Everything about real hosts is documentation and help-text based. A flag that exists can still behave differently; role enforcement marked `HOST_FLAG` has not been live-verified.
- Write detection is post-run and reports only; a run can already have changed files. Shell access cannot be removed from Codex.
- Redaction is pattern based and line oriented; a secret split across a 64 KiB read boundary or in an unfamiliar format can survive. The child environment allowlist and the absence of secrets in argv are the primary defences.
- The `.cmd` shim safety rule rejects characters instead of quoting them; legitimate paths containing those characters are blocked.
- `AH_ALLOW_REAL_HOST_EXECUTION` and `--approval-id` are not authentication.
- Process-tree cleanup on POSIX uses the process group; a descendant that changes its own session escapes it. On Windows, descendants spawned after the kill call are not covered.
- The new skill is not installed anywhere and is not in the installer's list.
- Test duration is dominated by the real timeout and cancel tests (about 12 seconds of the Windows run).
