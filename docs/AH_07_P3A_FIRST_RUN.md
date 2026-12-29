# AH-07 First Real Engineering Run: Peephole P3A-1 (Structured Worker Observability)

**Result: BLOCKED. The task was not completed and no product change was kept.** The harness did what it is built to do (independent checks rejected the change; the budget rule stopped the run), but it did not deliver the feature. Nothing here supports a claim of productivity gain or token saving; no before/after comparison was run.

## 1. Preparation (no AI call)

| Item | Result |
| --- | --- |
| agent-harness | PR #12 (head `5356d32`, all CI green) merged as `bd89289`; local main synced |
| Peephole `main` | remote and the existing local and WSL checkouts agree on `ebf08c8`; the Windows work repository, the baseline repository, and the WSL repository were only read (their HEADs were re-checked after the run: unchanged) |
| Dedicated clone | a new clone of the public repository outside every existing checkout, detached at `ebf08c8`, dependencies installed with `npm ci --ignore-scripts` |
| Windows controller | possible. On a clean clone `format:check`, `lint`, `typecheck` and the full Vitest suite pass on Windows (3,277 passed, 157 skipped = real gVisor and similar tests) in about 50 s. The earlier 16 Windows failures did not occur here, so they depend on the PATH of that machine, not on the repository |
| Linux checks in WSL | not used; WSL still has no native Node (see the runbook) |
| Profile | the repository profile stays DRAFT. A **pilot-scoped copy** (`profiles/peephole/prepare_p3a.py`, status APPROVED for this run only, by the requester's chat instruction) requires only `format`, `lint`, `typecheck`, `unit-tests` and the `test-results` evidence kind; the three real gVisor checks, measurements, job-results and residue evidence are **not** required because the change must not touch the sandbox and heavy host tests are out of scope. This is a weaker policy than the repository profile and applies to this pilot only |
| Separation | profile, evidence, ledger and spec live outside the clone; digest pinned in the spec; implementer write scope: `services/preview-worker/**` and one new test file; the policy and the evidence generator are outside that scope |
| Baseline through the runner | all four commands `PASS` in 51 s with the runner's minimal environment (before any AI call) |
| Credentials | subscription logins only (`claude.ai`, ChatGPT); no API-key variable present |

Pilot limits: 4 AI calls including retries, 1 retry, 600 s, 150,000 tokens, 0.50 USD estimate, unknown usage allowed (this run only; the cost cap is not enforceable for Codex, which reports no cost, and is checked only between calls).

## 2. What happened (ledger of 25 events)

| Step | Result |
| --- | --- |
| Implement (Claude Code, tools read/search/edit/write, no shell) | succeeded in 185 s; changed `services/preview-worker/worker.ts`, added `workerLog.ts` (207 lines) and `tests/previewWorkerLog.test.ts` (408 lines); no write outside the scope |
| Independent checks (runner, 4 commands) | `unit-tests` **PASS** (3,299 passed, 157 skipped: 22 more tests than the baseline); `format` **FAIL**; `lint` **FAIL** (`no-unsafe-finally`: a `throw` inside the cleanup `finally`); `typecheck` **FAIL** (several "possibly undefined" errors in the new test) |
| Verifier | `FAILED` (`REQUIRED_CHECK_FAILED`, plus `DUPLICATE_EVIDENCE_CONTENT`, a harness defect described below) |
| Retry | the controller scheduled the one allowed retry, then refused the second implementer call: **`TOKEN_BUDGET_EXHAUSTED`** |
| Reviewer (Codex) | **never ran**; no reviewer finding exists. The defects above were found by the ordinary checks |
| Final state | **`BLOCKED`** |

| Measure | Value |
| --- | --- |
| Real AI calls | 1 (implementer); retries used 1 (planned, not executed) |
| Known tokens | input 247,128 in total (18 uncached, 209,499 cache read, the rest cache writes as reported), output 19,186; **266,314 known tokens against the 150,000 limit** |
| Host-reported cost estimate | 0.3633 USD (client-side estimate, not billing); billed cost and subscription usage UNKNOWN |
| Time | 185 s for the call, about 55 s per check run; roughly 4 minutes of the 600 s |
| Manual interventions | 3 commands (initial run, one approval, one resume); no code or file edits during the run |
| Evidence | one bundle (`attempt-1`) bound to run `p3a-1-run-1` and commit `ebf08c8` (matches the pinned commit); logs, run records and test results with SHA-256 |
| Preserved artifacts | the attempt's files and diff were copied to an artifacts folder outside the clone, with hashes; the clone's working tree still contains the rejected change (it was not fixed by hand, as agreed) |

## 3. Findings about the harness (not about Peephole)

1. **Token budget cannot be met by one real code task.** A single implementer call read about 250k tokens (mostly cache reads) and exceeded the whole 150,000 budget. The rule is only checked between calls, as documented, so the overshoot happened before any check was possible, and the run correctly stopped afterwards. A useful budget needs a decision: count cache reads separately, set a larger limit, or limit per call (Claude Code has no per-call token cap flag that this adapter uses).
2. **An implementer without a shell cannot satisfy format, lint or typecheck.** The adapter deliberately grants only read, search, edit and write. The first attempt wrote plausible code that failed all three. Options for the owner: allow a controller-run formatter step before the checks (an ordinary program, not the agent), give the retry the names and messages of failed checks (today it gets only reason codes), or allow a narrow shell tool for the implementer (weaker isolation).
3. **Defect fixed: empty logs were treated as duplicate evidence.** Two silent commands produced identical empty log files and the verifier reported `DUPLICATE_EVIDENCE_CONTENT`, adding a false failure next to the real ones. The verifier now ignores zero-byte content in that rule; identical non-empty copies are still rejected (tests and a mutant added; full suite 298 tests passing).
4. **The reviewer cannot catch what is never reached.** The review is only called after the checks pass, so a failing change is never reviewed and no reviewer findings exist for this run.
5. Worth noting from the diff itself (read, not edited): the cleanup `throw error` inside `finally` is the kind of change that alters control flow in the safety-critical teardown path; the lint rule caught it. Whether the rest of the change preserves behaviour was **not** established (the existing 3,277 tests still passed).

## 4. State and next steps

The pilot is closed; it is not repeated automatically and no further AI call was made. Decisions needed from the owner before another attempt: the token limit or counting rule, whether the implementer gets formatter or retry feedback support, and whether to keep this pilot-scoped profile. No Peephole branch or pull request was created because the run did not succeed.
