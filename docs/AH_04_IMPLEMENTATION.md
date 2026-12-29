# AH-04 Implementation: Workflow Controller, Run Ledger, Budgets, Approvals

**Status:** implemented and tested offline with scripted fake hosts. No real host was called by the controller. Builds on AH-03 (PR #9), AH-02 (PR #8), AH-01 (PR #7). Results and limits: [AH_04_VERIFICATION.md](AH_04_VERIFICATION.md).

Python 3.11+ standard library only: no agent SDK, no LangGraph, no database, no network. Code lives in `tools/agent_harness/workflow/`; the offline demo and sandbox in `examples/ah04/`.

## 1. What it is

A small deterministic controller. It reads a workflow spec, drives a run through fixed states using the AH-03 host adapters and the AH-02 verifier, and records everything in a file ledger. **No model decides a state.** Hosts return data (a status, a text, usage); the controller applies fixed rules to that data. A reviewer's verdict is read from a literal `VERDICT:` line by a regular expression, and an absent line means `UNABLE_TO_REVIEW`.

## 2. States and transitions

States: `PENDING`, `PLANNING`, `IMPLEMENTING`, `REVIEWING`, `VERIFYING`, `APPROVAL_REQUIRED`, `COMPLETED`, `FAILED`, `INTERRUPTED`, `BLOCKED`.

| From | Allowed next |
| --- | --- |
| `PENDING` | `PLANNING`, `IMPLEMENTING`, `BLOCKED`, `FAILED` |
| `PLANNING` | `IMPLEMENTING`, `APPROVAL_REQUIRED`, `INTERRUPTED`, `BLOCKED`, `FAILED` |
| `IMPLEMENTING` | `REVIEWING`, `APPROVAL_REQUIRED`, `INTERRUPTED`, `BLOCKED`, `FAILED` |
| `REVIEWING` | `VERIFYING` (also when the review is skipped), `IMPLEMENTING` (budgeted retry), `APPROVAL_REQUIRED`, `INTERRUPTED`, `BLOCKED`, `FAILED` |
| `VERIFYING` | **`COMPLETED`**, `IMPLEMENTING` (budgeted retry), `APPROVAL_REQUIRED`, `INTERRUPTED`, `BLOCKED`, `FAILED` |
| `APPROVAL_REQUIRED` | `PLANNING`, `IMPLEMENTING`, `REVIEWING`, `VERIFYING`, `INTERRUPTED`, `FAILED` |
| `INTERRUPTED` | the four work states, `APPROVAL_REQUIRED`, `BLOCKED`, `FAILED` |
| `BLOCKED` | `PENDING` and the four work states, `FAILED` |
| `COMPLETED`, `FAILED` | nothing (terminal) |

Forbidden, and tested: anything into `COMPLETED` except from `VERIFYING`; any exit from a terminal state; `PENDING` to `VERIFYING`/`REVIEWING`/`COMPLETED`; skipping `VERIFYING`; a pause state (`APPROVAL_REQUIRED`, `INTERRUPTED`, `BLOCKED`) straight to `COMPLETED`. The table is checked on every transition (`states.check_transition`); an illegal one raises and is never recorded.

## 3. When COMPLETED is allowed

Only `_Run.h_verifying` can reach it, and only when all of these hold in the same invocation, from a **fresh** verifier run (never a stored result):

1. the AH-02 verifier, called by the controller with the controller's policy, returns `VERIFIED` (exit 0);
2. the verifier was given the run id and commit SHA from the spec, not from the evidence bundle, and its result carries the same run id and commit;
3. the result's `policyDigest` equals the digest pinned when the run was created (and, if the spec lists `requiredPolicyDigest`, that operator-supplied value);
4. `roles.decide_completion` agrees: no failed or scope-violating host call for any role, and a non-blocking reviewer verdict whenever a review was required;
5. before verification: the commit still matches (when `commit.check` is `git`), recorded artifact hashes are unchanged, and the evidence fingerprint did not change since the last check unless an implementer step ran in between;
6. every `gates` entry with `before: complete` has a granted, consumed approval.

`_Run.to` refuses `COMPLETED` unless the in-memory proof object exists. The AI cannot supply it: it is created by controller code from a verifier call the controller made.

## 4. Run ledger (`ledger.py`)

One directory per run, `<state-root>/<runId>/`, plus a lock file `<state-root>/<runId>.lock` and an optional `<runId>.cancel` flag.

- `ledger.jsonl`: append-only JSON Lines. Each event has `seq`, `ts`, `runId`, `type`, `data`, `prev`, `hash` where `hash = SHA-256(canonical JSON of the event without hash)` and `prev` is the previous event's hash (a hash chain). Each append is one `write` + `fsync` under the run lock.
- `head.json`: `{seq, hash}` of the last event, replaced atomically (temp file, `fsync`, `os.replace`) after every append. It detects truncation and rollback.
- State is **derived by replay** (`ledger.derive`), not stored separately, so there is no second copy to disagree with.

Recorded: task and run ids, project id, commit and `commit.check`, spec digest, pinned policy digest, budget, every state change with reasons and the state to resume to, every step start and finish (role, attempt, duration), every host call (status, failure reasons, policy violations, changed paths, telemetry record, result file path), retries, approval requests/grants/denials/uses, verification results (status, exit code, run id, commit, policy digest, evidence fingerprint, failure reasons), artifact hashes, review decisions, budget blocks, lock takeovers, cancel requests, and the completion proof. The next runnable step is the derived state plus `resumeState`/`workState`.

**Failure safety.**

| Condition | Behaviour |
| --- | --- |
| Edited, deleted, reordered, duplicated, or foreign-run line | `LedgerCorrupt`; the controller refuses (`BLOCKED`, reason `LEDGER_CORRUPT`), changes nothing, and never repairs. `status`, `resume`, `cancel`, and `approve` all refuse |
| Ledger or head file removed, or ledger rolled back behind `head.json` | refused (`LedgerCorrupt`) |
| Crash mid-write leaves a partial last line | only that partial final line is dropped, and the log continues; a complete but newline-less final event is kept |
| Crash between the append and the head update | accepted (head may lag by exactly one event) |
| Directory copied to another run id | refused (every event carries its run id) |

**What this is not.** Nothing is signed. Anyone who can rewrite the whole directory (ledger, head, spec) consistently can forge a history. The chain catches accidents, partial edits, and rollbacks, not a determined local attacker.

## 5. Concurrency and resume

- **One writer per run.** `RunLock` creates the lock file with `O_CREAT|O_EXCL` before touching the ledger; a second `run`, `resume`, `approve`, or `cancel` gets `RUN_LOCKED` (exit 5) and changes nothing. `run` also refuses an existing run directory (`RUN_ALREADY_EXISTS_USE_RESUME`). A lock whose owner is a dead process on the same host is taken over by renaming the stale file (only one contender can win the rename) and the takeover is recorded; on another host only a lease expiry (default 15 minutes) allows takeover; an unreadable lock is never taken over. Network file systems with weak `O_EXCL` are not supported.
- **Process death.** On `resume`, a step that started but never finished is closed as `INTERRUPTED` with its full time allowance charged to the wall budget (its real duration is unknown). The run then waits in `INTERRUPTED`:
  - an interrupted **write-capable** step (implementer) is *never* re-run on its own: the controller opens an approval request `rerun_interrupted_step`; after approval it re-runs once and counts a retry (and an agent call);
  - an interrupted read-only step (planner, reviewer) is re-run as a budgeted retry; with no retries left the run fails (`RETRY_BUDGET_EXHAUSTED_AFTER_INTERRUPTION`);
  - the crashed attempt still counts as an agent call and keeps its attempt number, so scripted and logged attempts do not collide.
- **Each host attempt has a unique task id** (`<task>-a<N>`), so the adapter's duplicate-execution guard cannot refuse a legitimate retry. (A bug found by the first test run.)
- **Resume checks**: the spec digest must equal the one recorded at creation (`SPEC_CHANGED_SINCE_RUN_CREATED`); the commit must still match; the policy digest, artifact hashes, and evidence fingerprint are re-checked before verification. A moved commit, rewritten evidence, changed artifact, or changed policy gives `BLOCKED`, never a silent continue.
- **No reuse of earlier results.** Verification is always re-run; stored verification events are only compared (fingerprint) and never accepted as proof. Approvals carry the run id in their digest; a digest from another run is unknown; each use of an approval is a recorded consumption bounded by the approved maximum. A bundle or evidence from an earlier run fails the verifier's run-id and commit checks.

## 6. Budgets (`budget.py`)

| Limit | What is actually enforced |
| --- | --- |
| `maxAgentCalls` | exact: checked before every host call; a call that started and crashed still counts |
| `maxRetries` | exact: the controller's own retry decisions (verifier failure, blocking review, retriable host failure, interrupted-step rerun) |
| `maxWallSeconds` | time spent in recorded steps (unknown durations charged in full); the remaining time becomes the call's timeout, and no call starts once exhausted |
| `maxTokens`, `maxCost` | **checked between calls** against what earlier calls reported (`totalInputTokens + outputTokens`; cost from one declared source, never mixed, one currency). A single call can exceed the cap: the hosts expose no live limit and the controller does not claim one |
| Unknown usage | never counted as zero. With a token or cost cap set, one call whose usage is `UNKNOWN` makes the next call `BLOCKED` (`TOKEN_BUDGET_UNVERIFIABLE`/`COST_BUDGET_UNVERIFIABLE`) unless `onUnknownUsage` is `allow`, in which case only the call and time limits protect the run |

Retry rules: a failed host call is retried only if its status and all reasons say another attempt could help. Auth errors, rate limits, missing approval, forbidden configuration, scope violations, read-only violations, and duplicate-execution refusals are never auto-retried (`BLOCKED` or `FAILED`). A verifier `FAILED`/`INSUFFICIENT_EVIDENCE` is retried once within budget with the verifier's **codes** as feedback; interrupted or invalid-input verification is not retried.

**Conditional reviewer.** Deterministic work never goes to a model. Before spending a reviewer call the controller runs the verifier itself; if it already fails, the review is skipped (`VERIFIER_ALREADY_FAILING_NO_REVIEW_SPENT`) and the failure goes straight to the retry path. A review is also skipped when nothing changed, or (mode `conditional`) when every changed path matches `skipGlobs`; `never` and `always` are explicit. Statistics, hashes, exit codes, and test counts are only ever computed by the verifier code.

## 7. Human approval gates (`gate`, `approve`)

Mechanism: the controller appends `approval_requested` (action, target, scope, run, task, request id) with a digest `SHA-256(task, run, action, target, scope, requestId)`, moves to `APPROVAL_REQUIRED`, and stops. `workflow approve --digest D --approver NAME` appends a grant or denial for exactly that digest. The next time the same gate runs it consumes the grant (bounded `maxUses`); a denial fails the run. A decision cannot be repeated, a digest cannot be used in another run, and an unknown or already-decided digest is refused.

| Gated action | Where it bites |
| --- | --- |
| `host_run` (real host call) | before the first real host call; the grant covers at most the run's call budget. Fake hosts imitating a real one use the same gate in tests |
| `rerun_interrupted_step` | before re-running a write-capable step after a crash |
| any spec `gates` entry (`merge_main`, `deploy_release`, `privilege_escalation`, `system_config_change`, `paid_api_call`, `credential_change`, `git_history_rewrite`, `write_outside_scope`) with `before: implement` or `complete` | the run waits in `APPROVAL_REQUIRED`; `COMPLETED` is not reachable until granted |

**Enforced versus only documented.**

| Policy | Status |
| --- | --- |
| Illegal state transitions, and COMPLETED without a fresh verifier proof | **Enforced by controller code** (and tests/mutants) |
| One writer per run, no duplicate run creation | **Enforced** by atomic file creation (local file systems) |
| Ledger accidents/rollback/foreign copies refused | **Enforced** (hash chain + head pointer); not tamper-proof |
| Call, retry, wall-time limits; blocking when token/cost usage is unknown | **Enforced** as described in section 6 |
| Token and cost caps are *exact* | **Not claimed**; checked between calls only |
| An interrupted write step is never re-run without a recorded decision | **Enforced** by the controller |
| Controller never merges, deploys, calls a paid API, changes credentials, rewrites history, or elevates privilege | **By absence**: there is no code path for any of them, and real host runs need `--allow-real-hosts`, `AH_ALLOW_REAL_HOST_EXECUTION=1`, and an approval. Gates for those actions only withhold *this controller's* completion; they cannot stop another tool or person who acts outside it |
| That the human who approved was authorized | **Not enforced.** `--approver` is free text; whoever can run the CLI as the same OS user can approve, edit the state directory, or read the digests. Approval files and environment variables are not a strong security boundary |
| Agents cannot touch the state directory or policy file | **Not enforced** by the OS. The spec loader rejects a policy file inside the implementer's write scope; keep `--state-root` and the policy outside any directory an agent can write |
| Write scope of the implementer | Post-run detection by the adapter (AH-03); a run that wrote outside scope fails, but the change is not reverted |
| Evidence authenticity | **Not provided.** The controller verifies evidence against hashes and the controller's identity expectations; it does not know who produced the files. In the demo and tests a fake implementer writes the evidence to imitate the project's own test tooling; in real use evidence should be produced outside the agent's write scope |

## 8. CLI

```text
python tools/ah.py workflow plan   SPEC.json --state-root DIR [--fake-script F]
python tools/ah.py workflow run    SPEC.json --state-root DIR [--fake-script F] [--allow-real-hosts] [--report json]
python tools/ah.py workflow resume SPEC.json --state-root DIR [...]
python tools/ah.py workflow status RUN_ID    --state-root DIR [--report json]
python tools/ah.py workflow cancel RUN_ID    --state-root DIR
python tools/ah.py workflow approve RUN_ID   --state-root DIR --digest D --approver NAME [--note T] [--deny]
```

`plan` validates the spec and prints states, budget, write scope, policy digest, commit expectation, and the approvals that will be needed; it executes nothing. `cancel` ends an idle run as `FAILED` (`CANCELLED_BY_USER`) or, if another process holds the run, writes a flag that the running controller polls (the host call is told to stop; a call that cannot be interrupted finishes first). Exit codes for `run`/`resume`: `0` COMPLETED, `1` FAILED, `2` input error, `3` APPROVAL_REQUIRED, `4` INTERRUPTED, `5` BLOCKED or refused (`RUN_LOCKED`, `LEDGER_CORRUPT`, ...), `70` internal error. A real host (`claude`/`codex`) additionally needs `--allow-real-hosts` and `AH_ALLOW_REAL_HOST_EXECUTION=1`; this phase never used them.

## 9. Spec (`ah.workflow.v1`)

Required: `schemaVersion`, `taskId`, `runId`, `projectId`, `projectRoot`, `commit {sha, check: git|none}`, `host` (`fake|claude|codex`), `steps.implement {prompt, writeScope[, extraTools]}`, `verify {bundle[, evidenceRoot, policy, requiredPolicyDigest]}`. Optional: `steps.plan`, `steps.review {mode, skipGlobs}`, `budget`, `hostTimeoutSeconds`, `gates`, `logRoot`. Unknown fields are rejected. The write scope must be explicit and relative. The verification policy is read by the controller, pinned by digest at creation, and must not lie inside the write scope.

## 10. Not done

- No real-host workflow run, and no multi-call real AI use; the only real calls in this phase were the two approved PONG pilot runs (AH-03).
- No planner/implementer/reviewer real-model quality evaluation, no cost or productivity measurement.
- No evidence production, test execution, or Git operations by the controller (it only reads `git rev-parse HEAD`).
- No signing, authentication of approvers, OS-level isolation of the state directory, network file system support, or distributed locking.
- Adding the `evidence-verification` skill to the installer is still open.
