# AH-06 Peephole Application Readiness and Runbook

**Status:** review and procedure only. The Peephole repository and the working Claude session were not touched, no gVisor or load test was run, and no AI call was made for this document. The profile is still a **DRAFT**; applying the harness to real Peephole work needs the owner decisions listed in section 4.

## 1. Review of the draft Peephole profile (`profiles/peephole/profile.json`)

| Item | Finding | Action needed |
| --- | --- | --- |
| Commands | `format:check`, `lint`, `typecheck` (`npm run -s ...`), `unit-tests` (`npm test`, Vitest parser), and three real gVisor test files run as `node node_modules/vitest/vitest.mjs run <file>`. All were taken from the P2B scripts (`p2b-linux-tests.sh`, `p2b-real.sh`) and are now **executable** by the runner. The profile loader checks them strictly (allowed executables `npm` and `node` only; no shell) | the owner confirms the exact argv and timeouts |
| Platform | Per the evidence follow-ups, the full suite on Windows fails in `tests/m12TestHostScript.test.ts` when the WSL launcher is first on `PATH` (16 tests). The three real gVisor files need Linux, and they changed host state in the audited runs. They are marked `platforms: ["linux"]`, `heavy: true` | decide where the controller runs (section 3); on Windows these checks are reported `NOT_RUN`, never passed |
| Required checks | seven names, each with a command (the profile loader now refuses a required check without one) | none |
| Policy | strict (identity required, tests must pass at least once, the same commit for all evidence). The audit of P2B and P2C failed this policy for two reasons (tests at other commits; four checks not run). Neither was relaxed | when new work is verified, run all required checks at the audited commit |
| Role scopes | implementer may write `services/**`, `core/**`, `tests/*.test.ts`, `tests/support/**`. Reading is unrestricted. Paths come from files seen in the evidence (`services/preview-worker/gvisor/...`, `core/runner/runnerLimits.ts`, `tests/*.test.ts`, `tests/support/...`), not from the repository tree itself | the owner confirms the layout; add `docs/**` if the implementer should write documents |
| Protected paths | `tests/baselines/**`, `tests/fixtures/baseline/**`, `scripts/verify/**`, `.agent-harness/**`, `evidence/**`, `package.json`, `package-lock.json` | confirm that these directories exist or are the right ones; note that the implementer cannot change dependencies |
| Test files | the implementer's scope includes `tests/*.test.ts`, so it may change tests. The runner would then judge the change by tests the agent edited | decide: either remove test files from the write scope for a first trial or keep them and rely on the reviewer; the harness detects only writes *outside* the scope |
| Approvals | heavy host tests, host state changes (the harness toggled `ip_forward` and a manual `umount` was needed in the audited runs), privilege escalation (copier tests as root), system configuration, evidence deletion, real AI workflow, paid API, merge, release | unchanged; none is performed by agent-harness |
| Resource limits | taken from the load harness guard values; descriptive only, nothing enforces them in AH-06 | none |

## 2. Procedure for a first real use (after the owner approves the profile)

1. **Place the trusted material outside every agent-writable path** and give it restrictive permissions (for example a separate directory owned by the operator, read-only to the account the agent hosts run under): the approved profile, the evidence output root, and the controller state directory. This is the only OS-level separation available; agent-harness cannot create it.
2. **Approve the profile:** set `status` to `APPROVED`, compute `python tools/ah.py profile digest <profile>`, and keep the digest where the agent cannot edit it (it goes into the spec as `checks.profileDigest`; `profile check-spec` also verifies the spec against it).
3. **Pin the work:** a clean checkout (a separate clone or worktree, not the directory another session is editing); record the commit with `git rev-parse HEAD`; the spec's `commit.sha` is that value with `check: git`.
4. **Write the spec** (template in section 5) with an explicit write scope that is a subset of the profile's, limits (calls, retries, wall time, tokens, cost), `hosts` for each role, and `checks` pointing at the profile, its digest, and the evidence root.
5. **Rehearse with fake hosts** on the same clone: `workflow plan`, then `workflow run --fake-script ...`. This checks the profile, paths, and commands without any AI call (the runner does run the real project commands; use a clone and only light commands the first time).
6. **Real run** only with a recorded owner approval: `--allow-real-hosts`, `AH_ALLOW_REAL_HOST_EXECUTION=1`, and `workflow approve` for each host and for each heavy command.
7. **Review the result:** the controller's `completed` event carries the verifier status; the evidence directory holds every log, run record, hash, and the bundle. A `COMPLETED` run still needs the human merge decision (not automated).
8. **If a run is `BLOCKED`, `FAILED`, or `INTERRUPTED`:** read the reasons in `workflow status`; resume with `workflow resume`; never edit the ledger or the evidence to make a run pass.

## 3. Where the controller must run (decision needed)

The real tests need Linux and Node as used in the evidence runs (WSL Ubuntu with a repository under the Linux file system). The Claude Code and Codex CLIs observed in the pilot are the Windows installations. Whether the same CLIs are installed and logged in inside WSL, and whether agent sessions already operate on the WSL checkout, is **UNKNOWN**. Options:

| Option | Consequence |
| --- | --- |
| Controller on Windows, project clone on Windows | `format`, `lint`, `typecheck` can run; the Windows `unit-tests` run has known failures; the three real tests are `NOT_RUN`: the strict policy then ends `INSUFFICIENT_EVIDENCE` by design |
| Controller and runner inside WSL, host CLIs installed and logged in there | everything can run, including the heavy tests with approvals; needs an extra login and per-environment subscription use |
| Split: AI steps on Windows, checks in WSL | requires a runner that executes commands through `wsl.exe`; not implemented (it would need the profile to allow `wsl.exe` with a fixed script path reviewed by the owner) |

## 4. Not ready yet: open items

1. The profile has not been reviewed or approved by the owner.
2. Environment decision (section 3) and WSL installs of the host CLIs (UNKNOWN).
3. The test-file write-scope decision (section 1).
4. A clean clone or worktree dedicated to harness runs.
5. Permissions for the trusted directories (section 2, step 1).
6. A decision on the tests-at-another-commit finding from the audit (re-run required checks at one commit for new work).
7. Real heavy tests need the owner's approval each time and are outside AH-06's scope.

## 5. Spec template for a Peephole run (placeholders)

```json
{
  "schemaVersion": "ah.workflow.v1",
  "taskId": "<task id>", "runId": "<unique run id>", "projectId": "peephole",
  "projectRoot": "<absolute path of the dedicated clone>",
  "commit": {"sha": "<git rev-parse HEAD of that clone>", "check": "git"},
  "host": "claude",
  "hosts": {"planner": "claude", "implementer": "claude", "reviewer": "codex"},
  "steps": {"plan": {"enabled": true, "prompt": "<plan request>"},
            "implement": {"prompt": "<task>", "writeScope": ["services/**", "core/**"]},
            "review": {"mode": "conditional"}},
  "checks": {"profile": "<absolute path of the approved profile outside the clone>", "profileDigest": "<owner-supplied digest>",
             "outputRoot": "<absolute evidence directory outside the clone>"},
  "budget": {"maxAgentCalls": 4, "maxRetries": 1, "maxWallSeconds": 3600, "maxTokens": 150000, "maxCost": "0.50", "costSource": "hostReportedEstimate"},
  "hostTimeoutSeconds": 120
}
```

Run `python tools/ah.py profile check-spec <profile> <spec> --expect-profile-digest <digest>` before `workflow run`. For a spec with a `checks` section, `check-spec` requires `checks.profileDigest` to equal the profile's digest; the controller takes the commands and the policy from that profile and pins its policy digest when the run is created.
