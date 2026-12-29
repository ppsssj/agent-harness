# AH-03 Implementation: Host Adapters, Agent Roles, Evidence Verification Skill

**Status:** implemented and tested offline; the only real model calls were the two approved PONG pilot runs ([AH_03_PILOT_RESULTS.md](AH_03_PILOT_RESULTS.md)). Builds on AH-02 (PR #8) and AH-01 (PR #7). Host facts: [AH_03_HOST_CAPABILITIES.md](AH_03_HOST_CAPABILITIES.md). Live-compatibility plan (not executed): [AH_03_PILOT_PLAN.md](AH_03_PILOT_PLAN.md). Results and limits: [AH_03_VERIFICATION.md](AH_03_VERIFICATION.md).

Python 3.11+ standard library only. No new agent framework, no orchestration runtime, no external SDK, no global setting or skill installation, no API key. Peephole, Cogic, existing skills, and the installer are unchanged.

## 1. AH-02 follow-up fix (review finding F1)

An independent review of AH-02 (contract against code, plus 8,000 fuzz inputs with no crash) found one meaningful defect: under the **default policy a bare `PASS` outcome claim with zero evidence was `VERIFIED` (exit 0)**, contradicting "missing required information is never success". Fixed in the first commit of this branch, not in PR #8:

- New policy field `passRequiresEvidenceKinds` (default `["test-results"]`): a `PASS` claim needs usable current evidence of each listed kind, else `INSUFFICIENT_EVIDENCE` (exit 3). `[]` is an explicit opt-out.
- Unexpected exceptions now exit `70` instead of Python's default `1`, which looked like a `FAILED` verdict.
- Tests (3 new), 2 new mutants, regenerated goldens, contract updated. Effect on AH-02 users: bundles that relied on a PASS claim with no test evidence now need `--policy` with the opt-out.

## 2. Host adapter contract (`tools/agent_harness/hosts/`)

**Request** (`HostRequest`): `task_id`, `run_id`, `project_root`, `role`, `prompt`, `timeout_s` (1..600 s), `policy` (`ExecutionPolicy`), `model_preference`, `log_root`. Malformed requests raise `InputError`; they are caller bugs, not host outcomes.

**ExecutionPolicy** grants nothing by default: `allow_tools` (host-neutral `read, search, edit, write, shell, web`), `write_scope` (relative globs; empty = read-only), `host_limited_ok` (accept a host that cannot enforce the tool list exactly), `allow_api_key` (must stay false), `require_subscription_auth`, `accept_user_extensions`, `check_writes`, `approval_id`, `max_output_bytes`.

**Result** (`ah.host-result.v1`, also written to `<log_root>/<runId>/<taskId>-<role>/host-result.json`):

| Field | Meaning |
| --- | --- |
| `executionStatus` | `SUCCEEDED`, `FAILED`, `TIMED_OUT`, `CANCELLED`, `BLOCKED` (refused before spawning), `UNSUPPORTED` (host cannot honour an option exactly), `INVALID_OUTPUT` (exit 0 but unparseable, partial, or without a terminal result), `ERROR` (spawn failure). The skeleton defaults to `ERROR`, never success |
| `exitCode`, `timedOut`, `cancelled` | as observed; `exitCode` is `null` when no process finished |
| `durationMs`, `sessionId`, `model`, `authMethod` | `{status, value, reason?}`; `UNKNOWN` when not measured or not reported |
| `stdoutPath`, `stderrPath`, `resultPath` | logs are redacted copies; raw bounded output stays in memory for parsing |
| `structuredResult` | text (redacted, capped) and flags from the host's own final event |
| `telemetry`, `telemetryStatus` | an AH-02 `ah.telemetry.v1` record or `null`; `NOT_RUN`, `NOT_AVAILABLE`, `UNPARSEABLE`, `COMPLETE`, `INCOMPLETE` |
| `failureReasons`, `unsupported`, `warnings`, `policyViolations`, `changedPaths` | codes, never free-form success text |
| `argv` | host arguments without the prompt (prompt is on stdin), redacted |
| `retries` | always `0`; there is no retry logic |

**Pipeline** (`base.HostAdapter.run`): validate; refuse API-key policy; require an approval id for real adapters; build a child environment from an allowlist; build argv from fixed flags and validated values; refuse forbidden flags and, for Windows `.cmd` shims, unsafe characters; real adapters run a preflight (status commands only, no model call) that must confirm a subscription login and no user-level hooks; snapshot the project tree; create the run directory atomically (a second run of the same task/role/run is `BLOCKED` as `DUPLICATE_EXECUTION`); run without a shell with timeout, cancellation, bounded output, redaction and process-tree cleanup; snapshot again and report writes; classify the output; attach telemetry via the AH-02 normalizer (never estimating tokens); record.

**Status rules that prevent false success.** `SUCCEEDED` requires exit 0, complete parseable output with a terminal result (Claude `result` event with `is_error == false`; Codex a completed turn with no failed turn or error event), no truncation, and no policy violation. A run that wrote outside its scope or modified anything as a read-only role is downgraded to `FAILED` even if the host said success. Missing `is_error` is not "no error". Telemetry gaps do not change the execution status but leave `UNKNOWN` fields.

## 3. Adapters

| Adapter | Real? | Notes |
| --- | --- | --- |
| `ClaudeCodeAdapter` | yes | `claude -p --output-format json --tools <list> --no-session-persistence --setting-sources user --strict-mcp-config --disable-slash-commands --permission-prompts none [--allowedTools <list>] [--permission-mode acceptEdits only with edit/write] [--model M]`; prompt on stdin. Preflight: `claude auth status --json` must say `claude.ai`/`firstParty`; user settings must not declare hooks |
| `CodexAdapter` | yes | `codex exec --json --ephemeral --ignore-user-config --ignore-rules --skip-git-repo-check --sandbox <read-only|workspace-write> -C <root> [-m M] -`; prompt on stdin. Preflight: `codex login status` must show a ChatGPT login without an API key. `UNSUPPORTED` when the policy's tool list cannot be enforced and `host_limited_ok` is not set, or when `web` is requested |
| `FakeAdapter` | no | Scripted stdout/stderr/exit/timeout/cancel/spawn error/file writes, with the real adapters' argv builder and output parser; `real=True` exercises the approval and preflight gates. No process is started |

Never used: `--dangerously-*`, `bypassPermissions`, `--bare` (API-key only), `--trust`, `--approve-for-me`, `danger-full-access`, cloud/remote/worktree flags, `--resume`/`--continue`/`--session-id`. These are listed in `FORBIDDEN_FLAGS`; an argv containing one is `BLOCKED`.

**Process safety.** No shell. The child environment is an allowlist; API-key, token, cloud-credential, and base-URL variables are never passed (only their names are reported). On timeout or cancel the whole process tree is killed (`taskkill /T /F` on Windows, process-group kill on POSIX) and pipes are drained and closed. Log lines are redacted (token shapes and secret-named key=value pairs) before being written; redaction is best effort and the child environment and argv are the primary defences.

**Write detection.** Before and after the run the adapter snapshots the project tree (path, size, mtime, and SHA-256 for files up to 2 MiB, skipping `.git`); a tree over 50,000 files is `BLOCKED` rather than unchecked. This is **post-run detection**: it reports violations, it does not prevent or revert writes.

## 4. Agent roles (`agents/roles.json`, `tools/agent_harness/roles.py`)

| Role | Host | Reads | Writes | Tools | Verification responsibility |
| --- | --- | --- | --- | --- | --- |
| planner | yes | named project files | none | read, search | none; a plan is not evidence |
| implementer | yes | project | explicit task-supplied globs only (required) | read, search, edit, write (shell only by explicit grant) | none; its success statements are claims |
| reviewer | yes | project, diff, verifier result; **not** the implementer's narrative | none | read, search | findings only; approval counts for nothing unless the verifier says `VERIFIED` |
| verifier | no (deterministic) | evidence bundle and root | its result file, outside the evidence root | none | sole source of the status: `tools/ah.py evidence verify` |
| reporter | yes | verifier result | report path | read | quotes the verifier status; may not upgrade it |

Each role lists input, output, exit conditions, and an `enforcement` map using these levels: `HOST_FLAG` (passed to the host, not live-verified), `ADAPTER_CHECK` (post-run detection), `ADAPTER_PRECONDITION` (checked before the run), `CODE_GATE` (deterministic code decides), `BY_CONSTRUCTION` (the builder cannot include the forbidden material), `POLICY_ONLY` (written rule, nothing enforces it), `NOT_ENFORCEABLE`.

**Enforced versus documented.**

| Rule | Level |
| --- | --- |
| Verifier status comes from AH-02, not from a model | `CODE_GATE` (`decide_completion`) |
| Reviewer approval cannot complete a task | `CODE_GATE` (completion needs a `VERIFIED` result for the same runId, exit 0, a non-blocking review when required, and no failed or violating host runs) |
| Reviewer does not receive implementer claims | `BY_CONSTRUCTION` (`build_reviewer_prompt` raises if given them); a reviewer fed a different prompt by other code is `POLICY_ONLY` |
| Read-only roles do not write | `HOST_FLAG` (Claude tool list, Codex read-only sandbox) plus `ADAPTER_CHECK` (a write fails the run); not prevented |
| Implementer stays in scope | `ADAPTER_CHECK` only (detected after the fact) |
| No shell for planner/reviewer | `HOST_FLAG` on Claude; **not enforceable on Codex** |
| Real runs need approval and a subscription login | `ADAPTER_PRECONDITION` |
| Reviewer reads the right things, reports honestly, reporter wording | `POLICY_ONLY` |

`decide_completion` returns `COMPLETE` only if all of that holds; the CLI form is `ah completion --verification RESULT.json --expect-run-id ID [--review-verdict V]` (exit 0 only when `COMPLETE`).

Full multi-agent execution, persistent run state, and approval management are AH-04; nothing here schedules roles or loops.

## 5. Evidence-verification skill

`skills/evidence-verification/SKILL.md` plus `templates/evidence-verification-report.md`. It tells an agent to record raw results, write the structured bundle, take the expected runId and commit from outside the bundle, run the verifier, refuse completion unless exit 0, and write the report from the verifier output. Division of labour with the existing `verification` skill: `verification` chooses and runs the project's own gates and records PASS/FAIL/NOT RUN; `evidence-verification` proves that a *reported* outcome matches recorded evidence. The skill is a source file only: **it is not installed anywhere and the installer was not changed**, so the installer's fixed list of nine skills does not include it yet (a later change must add it; the installer tests still pass with the extra directory present).

## 6. CLI additions

```text
python tools/ah.py host roles [--report json]
python tools/ah.py host plan --host claude|codex|fake [--isolated-temp] [--no-tools] [--role R] [--write-scope G] [--model M] [--prompt T | --prompt-file F] [--timeout S]
python tools/ah.py host run  --host ... [same options] [--approval-id ID] [--log-root DIR] [--scenario FILE --flavor claude|codex] [--report json]
python tools/ah.py completion --verification FILE --expect-run-id ID [--review-verdict V] [--no-review-required] [--host-result FILE ...]
```

`host plan` starts nothing and prints the exact argv tail, prompt delivery, limits, unsupported options, and capabilities. `host run` against `claude` or `codex` additionally refuses unless **both** `--approval-id` and the environment variable `AH_ALLOW_REAL_HOST_EXECUTION=1` are present; these are speed bumps against accidents, not authentication. Exit codes of `host run`: `0` succeeded, `1` failed/timed out/cancelled/invalid output/error, `2` input error, `5` blocked, `6` unsupported.

## 7. Not done

- Any real host execution, live verification of any flag, or real-output fixture (see the pilot plan).
- Multi-agent scheduling, persistent state, resume, approvals as data (AH-04).
- Declaring a Codex model for price estimates; Peephole/Cogic profiles; installer support for the new skill; license (still none; MIT remains a candidate and is not decided here).
