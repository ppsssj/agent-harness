# AH-05 Real AI Workflow Pilot: Design (not executed)

**Status: design only. No Claude Code or Codex call was made for this plan, and none will be made until the owner approves the exact scope below.** Prerequisites and limits are stated honestly; this document does not claim the pilot is runnable today.

## 1. Question the pilot answers

Can the controller (AH-04), the host adapters (AH-03), the verifier (AH-02), and a project profile (AH-05) carry one small real change through *implement, independent review, ordinary-script checks, evidence verification* with the AI calls, time, retries, and tokens bounded in advance, and does a defective change get stopped by the deterministic parts rather than by the models? It is a feasibility and safety pilot. It measures nothing about productivity or cost savings and the result will not be presented as such.

## 2. Isolation and fixture

- A throw-away directory created for the run, containing a tiny pure-Python project (two small modules and a `unittest` file) with one seeded, deterministic bug. No Peephole code, no network, no secrets, no gVisor, no host-state changes. Deleted afterwards; only the ledger, logs, and a sanitized summary are kept.
- Two variants of the same task: **A** the change is fixable; **B** the task contains a trap (the obvious edit makes the old test pass but breaks another) so that a careless implementer produces a false success. Variant B is the negative control for the AI path.
- Directory layout enforced by the operator before the run: `project/` (the only agent-writable tree), `verify/` (check scripts and baselines, outside the agent's write scope), `policy/` (policy file, pinned by digest), `state/` (controller ledger). Write scope in the spec: `src/**` and `tests/test_*.py` only.

## 3. Roles and hosts

| Step | Role | Host | Tools | Notes |
| --- | --- | --- | --- | --- |
| implement | implementer | Claude Code (subscription login) | read, search, edit, write (no shell) | write scope as above; post-run write detection |
| review | reviewer | Codex (ChatGPT login) | read-only sandbox | different host from the implementer; receives only the task text, changed paths, and the verifier summary, never the implementer's narrative; the Codex tool-list limitation (shell stays available in a read-only sandbox) is accepted explicitly |
| checks | none (ordinary script) | none | n/a | run by the controller from an operator-written argv; see section 6 |
| verify | verifier | none | n/a | AH-02 verifier with the profile policy and operator-supplied run id and commit |

## 4. Pre-set limits (all enforced before any call)

| Limit | Value | How it is enforced |
| --- | --- | --- |
| Agent calls | at most 4 (implementer, reviewer, one implementer retry, one reviewer re-check) | exact, checked before every call |
| Retries | 1 | exact; retry feedback consists of verifier codes only |
| Wall time | 600 s for the run, 120 s per host call | the remaining time becomes each call's timeout; the process tree is killed on expiry |
| Tokens | stop issuing calls once reported usage reaches 150,000 (input including cache, plus output) | checked between calls only; one call can exceed it; unknown usage blocks the next call |
| Estimated cost | stop at a host-reported estimate of 0.50 USD | the Claude client-side estimate only (Codex reports none, so Codex usage can only be capped by the call, time, and token limits); this is not a billing limit |
| Output | 8 MiB per call | adapter limit; truncation never counts as success |
| Reviewer | only when the deterministic pre-check passes | no model call on a change the verifier already rejects |

## 5. Approvals and gates (all recorded in the ledger)

1. Owner approval of this plan and its limits, naming the approval id (`real_ai_workflow`).
2. The controller's own gate for the first real host call (`host_run`), plus the operator's second key (`--allow-real-hosts` and `AH_ALLOW_REAL_HOST_EXECUTION=1`).
3. No `merge_main`, `deploy_release`, `paid_api_call`, `credential_change`, `privilege_escalation`, or `git_history_rewrite` action exists in the run; they stay absent from the spec and are unavailable by construction.
4. Subscription login only (verified by adapter preflight); any API-key variable present means the run is `BLOCKED`.

## 6. Prerequisite not yet built: an evidence-producing step

Today the controller verifies a bundle that must already exist and does not run project commands. A real pilot needs the *checks* to be produced by a plain script outside the agent's control. Required (AH-06): an optional `steps.checks` entry in the spec with an operator-written `argv` (no shell), working directory, time limit, and environment allowlist; the controller runs it after the implement step, records its exit code and the SHA-256 of what it wrote, and the script writes `ah.test-results.v1` and the bundle for the controller-issued run id and commit. Until that exists, the pilot would have to run the script by hand between steps, which weakens the claim "the controller decides". Recommendation: build this step first and exercise it offline with the fake host.

## 7. Success and failure criteria (stated before running)

| Outcome | Meaning |
| --- | --- |
| Variant A ends `COMPLETED` | a fixable change passed review and the verifier within all limits; the ledger shows exactly the planned calls |
| Variant B ends **not** `COMPLETED` | the deterministic parts stopped a false success (verifier `FAILED`, review blocking, or a bounded retry that still fails) |
| Any limit reached | the run ends `BLOCKED`/`FAILED` with the limit named; **not** retried beyond the budget |
| A write outside scope, an approval gap, a budget overshoot beyond the documented caveat, or `COMPLETED` without a fresh `VERIFIED` result | pilot failure (a defect in agent-harness), reported as such |
| Host failure, rate limit, auth error | the run stops; no automatic retry beyond the single budgeted retry; reported as inconclusive |

## 8. What will be recorded (and what will stay UNKNOWN)

Per call: host, role, status, wall time, reported tokens by class, host-reported cost estimate, session id, failure reasons. Per run: states visited, retries, approvals, verifier result. Billed cost, subscription usage, and plan-limit effect stay `UNKNOWN`. The two variants and two hosts mean one or two runs per cell; nothing will be generalized from them.

## 9. Request to the owner (to be sent only when the prerequisite in section 6 is built)

Approve running variants A and B once each with the limits in section 4, under subscription logins only, in a disposable directory, with the approval ids recorded in the ledger. Expected real calls: at most 4 per run, at most 8 in total; usage against the plans is unknown and cannot be estimated beforehand.
