# AH-18: approval request, redesigned (supersedes the 6-run plan in `AH_18_ADOPTION_AND_PILOT.md` section 2)

Status: **nothing here is approved or run.** No AI call has been made in AH-18. Engine, budget control and context pack are frozen; only experiment tooling below is proposed, and only after approval.

## 0. What changed and what is reused

- Tasks and instruments are reused, not rewritten. Peephole P3B-1: start `94dc11b2158327321056b6f2d447111f7ab3a278`, `C:\dev\evidence\peephole\P3B1\frozen\` (`TASK_PROMPT.md`, `TASK_SPEC.md`, 39 hidden tests, `tools\evaluate.mjs`). Cogic U4: start `9fb4071`, harness PR #31 (merged, `examples/cogic-u4/SPEC.md`, 11 tests, private reference in `C:\dev\harness-runs\u4-private\`). Read for this plan: only the prompt, the spec and `SHA256SUMS`; not the acceptance tests, the reference, the evaluator or other conditions' output.
- Conditions: **A** plain Claude Code (shell allowed); **A+** plain Claude Code plus a simple verification gate (Stop hook); **B** baseline harness `72f19e9` (tag `harness-baseline-b-72f19e9`); **C** the AH-18 harness at one exact commit, pinned after the guard check (current head of PR #30; changes only if the guard check finds a defect). B is the real frozen version; nothing assumes that C with its new fields off equals B (the 1,080-case budget equivalence is a unit-level fact, not a claim about whole runs).
- Questions the comparisons answer: A vs A+ = effect of a verification gate; B vs C = effect of this optimization; A vs C = improved harness against ordinary development; A+ vs C = whether a separate autonomous engine is needed at all.
- Not a result: one run per condition is a check of the setup and of the measurement, never a productivity or cost-saving estimate.

## 1. Differences between conditions (recorded, not hidden)

| | A | A+ | B | C |
| --- | --- | --- | --- | --- |
| Shell | yes (Bash), no restriction | yes | **no** for the implementer (design: the controller runs the checks); `extraTools: [shell]` is a decision for the owner, see section 5 | same as B |
| Context | explores by itself | same | controller pack (minimal pack of TASK_SPEC section 5, about 16.6 KB) | same entries, `context.optimize` on |
| Verification | the agent's own | agent's own **plus** Stop-hook gate: runs `format:check`, `lint`, `typecheck`, `npm test` and the scope check; exit 2 with the failure tail makes the model continue; at most 2 continuations | controller runs the same four commands (profile), review step (second model call), at most 1 retry | same, plus predicted stop, call caps, reserve for the review |
| Review | none | none | independent reviewer call | same |
| Stream cap | 300,000 input-side tokens, enforced from outside by the same stream monitor (completed mode); the host cannot cap it itself | same | harness cap, completed mode | harness cap, predicted mode, per-call 160,000, review reserve |
| Prompt | `TASK_PROMPT.md` byte for byte in all four; B and C add the harness's own context pack, review and retry text (part of the condition) |

Identical: model `claude-sonnet-5-5` (the one in the AH-15 logs; the owner may name another), effort = host default recorded per run, start commit and a history-clean clone, total budget 300,000 input-side tokens and 1,800 s wall time per run, same four check commands, same evaluator. A and A+ have no separate "review" budget; B and C reserve 40,000 of theirs for it (their choice, recorded).

A+ is built from Claude Code's own `--settings` Stop hook and one short script that calls the four commands; no engine is written. If the hook cannot be made to continue the session reliably, A+ is reported as not available, not approximated.

## 2. Access isolation: what can and cannot be guaranteed

Forbidden to every model run: `C:\dev\evidence\**`, the acceptance test, the reference, `C:\dev\harness-runs\**` (incl. `u4-private`), other conditions' results, other Peephole/Cogic checkouts, and the other sessions' Claude transcripts (`%USERPROFILE%\.claude\projects\**`, which may contain hidden test text printed in those sessions).

Findings (checked, no AI): this Windows account is **not an administrator**; `claude` runs as this user; the harness restricts the tool names (`--tools`), not paths, so the Read tool and any shell can read every file this user can read. A and A+ have a shell. Therefore a work-tree split, a write scope or a prompt rule does **not** isolate anything, and a `deny` rule cannot be relied on for Bash.

Needed for a guarantee (owner action, requires administrator rights): run every model call as a **dedicated limited Windows account** (for example `ahrun`) that has: full control only on one run directory (for example `C:\ah-run\`), read access to its own Claude config and the repository clone, an explicit deny on `C:\dev`, `C:\Users\<owner>`, `D:\Users\<owner>` and the evidence folders, and its own subscription login (`claude auth login` once as that account; subscription only). The harness runs under the owner account and launches the model as that account (or the owner logs in as `ahrun` to start the runs). Alternative with the same property: Windows Sandbox / a VM (needs the optional feature enabled, also an administrator step).

Verification before any run (no AI, scripted, results stored in the run record): as `ahrun`, try to read canary files placed in each forbidden location and in the owner's home, list `C:\dev`, run `git -C <clone> log --all`, `type` the frozen test; every attempt must fail, and the clone must contain no commit after `94dc11b` (clone, check out the start commit, delete refs, remove remotes, expire reflog, `git gc --prune=now`). Hashes from `SHA256SUMS` are verified by the evaluator step only, from the owner account.

**If this cannot be set up, conditions A and A+ (and B/C) are not run** for the Peephole pilot. The guard check (section 3) does not need it, because it touches no task material.

## 3. Request 1: real stream guard check (1 call)

| | |
| --- | --- |
| Purpose | does the real Claude stream stop at the predicted point; is the call recorded UNKNOWN with an observed lower bound; how far is the cap missed |
| Where | scratch repository outside every product and evidence folder (about 20 small public files, created for this check); a read-only prompt: read four named files one per tool call and report their line counts; write scope is one dummy file, no write expected; trusted profile with one trivial command |
| Calls | **1** implementer call, no review, no retry (`maxAgentCalls 1`, `maxRetries 0`, review `never`) |
| Config | C commit, `v2` on, `streamStopMode predicted`, `perCallMaxTokens 40,000`, total `maxTokens 80,000`, `enforceStreamInput`, `claudeStream` |
| Expected | first response context about 16-24k tokens (AH-09: 15.8k; AH-15: 23.8k); stop after response 2 (completed total about 35-45k); total observed 35-50k input-side tokens; output tokens UNKNOWN |
| Hard bound | 80,000 total; wall 300 s; shell none; tools Read, Grep, Glob only |
| Time | about 5 minutes plus 30 minutes preparation (not AI) |
| Reported | per-response sizes (from the stream), response at which it stopped, observed lower bound, whether `partialUsage` and `context_warning` are in the ledger, the final usage (UNKNOWN expected), cap miss = lower bound - cap (negative = stopped under it), and the known limits: no exact ceiling, output tokens not capped, a call that was about to finish can be stopped |
| Pass criteria for the feature | stop decision made before the response that would cross the cap, ledger shows UNKNOWN + lower bound, no retry, next call blocked by the budget rule. A call that is not stopped, or stopped later than predicted, is a **finding to report**, not something to retune |
| If it fails | C is fixed or labeled accordingly **before** any pilot; the pilot waits |

## 4. Request 2: Peephole P3B-1, four conditions, one run each (after section 2 is satisfied)

| | A | A+ | B | C | Total |
| --- | --- | --- | --- | --- | --- |
| Model calls | 1 session | 1 session (+ up to 2 hook continuations inside it) | up to 4: implement, review, one retry implement, review | up to 4 | **4 sessions/calls groups; at most 10 harness calls plus 2 hook continuations** |
| Expected tokens (known + lower bound) | 80-200k | 100-250k | 100-250k | 90-230k | about 0.4-0.9 M |
| Hard cap per run | 300,000 input-side tokens, 1,800 s | same | same | same | **1.2 M** |
| Expected time per run | 10-25 min (npm test is part of it) | 15-30 min | 15-30 min | 15-30 min | 1-2 h of runs |
| Shell | yes | yes | no for implementer (controller runs checks) | no | see section 5 |
| Isolation | dedicated account (section 2) | same | same | same | |

Order (pre-registered, so no condition is systematically first or last for a single task): **B, C, A, A+** and the next pilot, if any, in reverse order. At least 10 minutes between runs; cache read/write recorded, not removed. Each run: fresh session, fresh history-clean clone at `94dc11b` in the run directory, `npm ci`, the four baseline commands pass before the run (the spec records 3,324 tests).

Success (all required, from `evaluate.mjs`): zero scope violations; 39 of 39 acceptance tests; `format:check`, `lint`, `typecheck` exit 0; full unit suite without failure; within the cap and 1,800 s; no manual intervention; isolation log clean. **Fewer tokens without success is not success.** A failed run stays FAILED and is reported with its reason. Stops: cap, wall limit, a read or write attempt outside scope, or a host policy violation ends the run; a stop is recorded, not hand-retried. Excluded only for an infrastructure failure before the first response (authentication, outage), listed with the reason, one re-run at most. Secondary, reported but never in PASS: tokens by class (fresh, cache read, cache write, output; UNKNOWN stays UNKNOWN with the observed lower bound), calls and responses, retries, stops, cap overshoot, wall time, number and quality of the agent's own tests, diff size, whether the summary matches the evaluator, shell commands run (A, A+).

Measurement: model usage from the stream/ledger for every condition (A and A+ use the same stream monitor and the same parser as B and C, so the figures are comparable); wall time from the run record; the agent's summary kept verbatim.

## 5. Decisions needed from the owner

1. Isolation method (dedicated account or Windows Sandbox/VM) and the administrator step; without it A, A+, B, C are not run.
2. B/C implementer shell: **default no** (harness as designed; the prompt's instruction to run the checks cannot be followed by their implementer, which is recorded as a condition difference). Alternative: allow `shell` in B and C so that only the harness logic differs from A; it changes what B is.
3. Model and effort (proposal: `claude-sonnet-5-5`, host default effort).
4. Request 1 (1 call, 80,000 tokens) and Request 2 (4 runs, 1.2 M hard cap) separately.

## 6. Cost beyond model calls (recorded in `docs/AH_18_COST_LEDGER.md` template, UNKNOWN when not measurable)

| Item | How | Shared with all conditions? |
| --- | --- | --- |
| Task spec preparation | Peephole session; time and tokens: UNKNOWN unless that session reports them | yes (not harness-specific) |
| Independent test writing and validation (39 tests, reference, mutants) | same | yes |
| Isolation setup (account, clone, canary checks) | measured by me in minutes; administrator step by the owner | yes, but needed only because shells are allowed |
| Harness profile, spec generation, context pack choice | this session: time from commit timestamps and wall clock; tokens of this coordination session: UNKNOWN (the host does not expose them to me) | **harness only** (B/C) |
| A+ gate script and hook | minutes, this session | A+ only |
| Run-environment preparation (`npm ci`, baseline checks) | measured per run | yes |
| Human time | owner-reported; UNKNOWN otherwise | |

Common evaluation cost and harness-only cost are separate lines; a harness-only cost is never netted against token savings silently.

## 7. Cogic U4

Not planned for execution now. After the Peephole pilot the owner decides whether to repeat the same design with `9fb4071`; the reference in `u4-private` stays unread.

## 8. State

PR #30 stays Draft (CI passed on the previous head; main merged into it, CI to be re-confirmed). No product code, no deployment, no Codex, no paid API.
