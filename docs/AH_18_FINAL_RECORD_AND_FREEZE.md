# AH-18 final record and freeze proposal

Own engine development of Agent Harness ends with AH-18 (owner decision). This is the final record of the Peephole P3B-1 pilot including the independent evaluation, what it does and does not show, and a freeze plan **submitted for approval**. Nothing here deletes any code or experiment material; nothing is merged without the owner's decision.

## 1. Final results (one run per condition; evaluator = frozen `evaluate.mjs`, run by the Peephole session)

| | A (shell) | A+ (shell + Stop gate) | B (baseline harness) | C (AH-18 harness) | A-no-shell (not the planned A) |
| --- | --- | --- | --- | --- | --- |
| **Independent verdict** | **PASS** | **PASS** | **PASS** | **PASS** | **FAIL** |
| Hidden acceptance | 39/39 | 39/39 | 39/39 | 39/39 | 39/39 |
| Scope violations | 0 | 0 | 0 | 0 | 0 |
| format / lint / typecheck / unit suite | pass x4 (3,332) | pass x4 (3,331) | pass x4 (3,332) | pass x4 (3,333) | format FAIL, typecheck FAIL (3 errors), lint pass, suite pass |
| Confirmed tokens | 270,895 | 219,090 | 138,103 | 202,593 | 88,985 |
| Host cost estimate (USD, not billing) | 0.235 | 0.201 | 0.380 | 0.364 | 0.170 |
| Run time | 233 s | 213 s | 281 s | 266 s | 49 s |
| Retries / gate continuations | 0 | 0 of 2 | 1 | 1 | 0 |
| Manual interventions | 0 | 0 | 0 | 0 | 0 |
| Product / own-test lines (evaluator) | 293 / 231 | 288 / 191 | 281 / 199 | 293 / 229 | 327 / 198 |
| Access audit | no violation observed | same | same | same | same |

Other approved-budget use: shell diagnostic call 52,674 tokens; guard checks 27,281 (guard not exercised) and at most 13,057 observed (guard stopped, usage UNKNOWN). Pilot total 972,340 of 1,200,000.

## 2. What the pilot does and does not show

**Not demonstrated (stated plainly):**
- **Token saving: not demonstrated.** C used 47 % more confirmed tokens than B from identical inputs; A+ used 8 % more than C and A used 34 % more than C, while B (the baseline harness) used the fewest of the four planned conditions. No consistent direction exists across the pairs, and the spread between B and C (identical inputs, cause UNKNOWN, model variation most consistent) is larger than most gaps.
- **Cost saving: not demonstrated.** The host cost estimate is the highest for B and C (0.38 / 0.36 USD) and lowest for plain Claude Code with a shell (0.20-0.24 USD), because the harness opens a new session per call and pays more cache-write tokens (48-51k against 21-25k). The estimate is the host's list-price figure, not a bill.
- **Quality improvement: not demonstrated.** Every condition with a shell, or with a harness running the checks, passed all independent criteria (A, A+, B, C: PASS, 39/39, all checks). The single failure (A-no-shell) is explained by missing shell access (it could not run the repository checks), not by an engine property. The pilot has no case where a harness or gate produced a better result than plain Claude Code with a shell.
- **The AH-18 stream controls:** exercised only in two scratch guard checks (the second stopped as designed, usage UNKNOWN, lower bound 13,057); never needed in the pilot.
- **Gate effect:** the A+ gate never blocked, so its effect is not measured.

**What it does show:** all four conditions can complete this task; the harness controls work as designed in unit tests and in one real stream stop; the pilot instrument had two defects found and fixed during the work (the host has no Bash tool without `CLAUDE_CODE_GIT_BASH_PATH`; an audit false positive); a shell-less condition cannot satisfy the repository's formatting and type gates.

**Limits:** one run per condition, no statistics, model variation visible between runs with identical inputs; read isolation not technically guaranteed (an audit with no violation observed is not evidence of isolation); a single task; B and C implementers had no shell by design and a review step, A and A+ the opposite; evaluator and task prepared by another session; this session's own cost and the other sessions' preparation cost are UNKNOWN.

## 3. Decision recorded
The Agent Harness engine is not adopted for product development on the basis of these results. Cogic U4 and any AH-19 comparison, further Context Pack optimization or a new controller are **not** pursued.

## 4. Freeze plan (for approval)

| # | Action | Reversible | Needs approval |
| --- | --- | --- | --- |
| 1 | Keep tag `harness-baseline-b-72f19e9` (already pushed). After the owner approves, add tag `ah18-frozen` on the final head of PR #30 | yes (tags can be removed) | yes (push) |
| 2 | Add a short `STATUS: FROZEN` banner to `README.md` and `docs/AH_18_FINAL_RECORD_AND_FREEZE.md` link: engine frozen after AH-18, controls opt-in and baseline-equivalent when off, benefits not demonstrated, no further engine work | yes | yes (edit on main via PR) |
| 3 | PR #30: **recommended: merge** after approval so that code, tests, tooling and all records live on `main` (all new behaviour is opt-in, CI green on Windows and Linux, 1,080-case baseline equivalence). Alternative: close without merging and keep the branch and tags only (records then live only on a branch). Only the owner merges | merge is not reversible without a revert | yes |
| 4 | Archive the raw run data **outside the repository without deleting the originals**: copy `C:\dev\harness-runs\ah18-p3b1`, `ah18-guard`, `ah18-guard2` (ledgers, host logs, specs, records, candidate clones without `node_modules`, which `npm ci` recreates) to `C:\dev\evidence\agent-harness\AH18\` with a SHA-256 manifest; the evaluator's evidence stays in `C:\dev\evidence\peephole\P3B1\` | yes (copy) | yes (new folder under the evidence area) |
| 5 | Keep the worktrees `C:\dev\harness-opt` and `C:\dev\harness-runs\ah18-harness-B` untouched while PR #30 is open; remove only after the merge decision, only on the owner's instruction | yes | yes |
| 6 | No further commits to engine files (`tools/agent_harness/**`); only documentation and the environment work below | policy | - |

Nothing in this plan changes `C:\dev\Cogic`, `C:\dev\Peephole` or their sessions.
