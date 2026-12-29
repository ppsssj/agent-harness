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

## 3. Where the controller must run (checked on this machine)

Checked without touching any project: from Windows, `wsl.exe` can run commands in the Ubuntu distribution, so a Windows controller calling a Linux command is possible. But the WSL side currently has **no native Node.js** (`node` is missing; `npm` resolves to the Windows installation through PATH interop and cannot run Linux tests), **no Claude Code CLI**, and a `codex` that is the Windows shim. A Peephole checkout exists in the WSL file system (its state was not inspected, to avoid touching it). Consequences:

| Option | Feasibility now |
| --- | --- |
| Controller and AI hosts on Windows; `format`/`lint`/`typecheck`/`unit-tests` on a Windows clone | possible now, but the Windows full suite has known failures (16 tests), and the three real gVisor tests are `NOT_RUN`, so the strict policy ends `INSUFFICIENT_EVIDENCE` by design |
| Controller on Windows, Linux checks through `wsl.exe` | **not implemented**: the runner has no WSL launcher. It would need a profile entry allowing `wsl.exe` with a fixed, owner-reviewed argument list, and Linux Node installed in WSL (a system change that was not made) |
| Everything inside WSL | needs Linux Node, Claude Code and Codex installed and logged in inside WSL (system changes, extra subscription logins); not done |

Update after the first real run ([AH_07_P3A_FIRST_RUN.md](AH_07_P3A_FIRST_RUN.md)): on a clean dedicated clone, `format`, `lint`, `typecheck` and the full unit suite all pass on Windows (the earlier 16 failures are specific to that machine's PATH), so the Windows-only first stage is workable for changes that need no real gVisor test.

Recommendation: first stage = Windows controller and Windows clone, with only the light checks and an explicit "Linux checks pending" status; second stage = add a reviewed `wsl.exe` command type (a small runner change with tests) and install Linux Node in WSL, after the owner approves both.

## 3a. Dedicated clone (do not use the working checkout)

Create the clone or worktree from the owner's repository **after** the owner agrees, outside any directory another session edits:

```text
git clone --no-hardlinks <peephole repository> <harness-clone-dir>      # or: git worktree add <dir> <commit>
git -C <harness-clone-dir> checkout --detach <audited commit>
```

Record `git rev-parse HEAD`, run the AI steps only there, and keep the profile, the evidence root, and the controller state in other directories that the AI hosts cannot write. Nothing in this procedure was executed for Peephole.

## 3b. Tests the implementer may write, and what it cannot change

The implementer may add or edit test files under its write scope (`tests/*.test.ts`, `tests/support/**`). It cannot change the independent verification: the required checks, the commands, the policy, the profile digest, the evidence generator, and the evidence root all live outside its write scope and outside the clone, and the controller reads only the runner's own bundle. Protected globs (baselines, `scripts/verify/**`, `package.json`, `package-lock.json`) are refused as write scope by `profile check-spec`. Honest limits: nothing stops an agent from weakening a test it is allowed to edit (the runner only counts passes), so the reviewer sees the diff, and the owner should read test changes in the first runs.

## 3c. First task: P3A observability (candidate, owner to confirm)

The detailed P3A plan was not read for this document, so the task below is a **proposal** to be checked against it: add one structured log field (for example a stable job or run identifier) to one existing job-lifecycle log line in the backend, plus one unit test asserting the field. Why it fits: one or two files under `services/**` or `core/**`, one test file, checkable by `unit-tests`, `typecheck`, `lint`, and `format` without any gVisor test; and it does not touch sandbox isolation. Excluded for the first run: anything in `services/preview-worker/gvisor/**`, resource limits, and any change needing a heavy host test. Real product work has not been started.

## 4. Not ready yet: open items

1. The profile has not been reviewed or approved by the owner.
2. Environment decision (section 3): the Windows-controller-plus-WSL structure needs a reviewed `wsl.exe` runner entry and Linux Node in WSL, neither of which exists yet.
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
