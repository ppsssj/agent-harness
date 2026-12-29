# AH-07A Token Overrun Investigation (P3A-1)

Scope: explain why one real implementer call in the P3A-1 run used 266,314 known tokens, from the raw records only. **No AI call was made for this investigation.** The failed run's evidence was not modified (the counterfactual check in section 5 used copies outside the clone).

## 1. What 266,314 is

Raw source: the host's single JSON result of the implementer call (kept in the run's host logs; a trimmed copy without text or session id is `examples/ah07/p3a_implementer_result.json`).

| Part | Tokens | Share | Note |
| --- | --- | --- | --- |
| Input, not cached | 18 | 0.0% | |
| Cache write | 37,611 | 14.1% | context stored for reuse (1-hour cache) |
| Cache read | 209,499 | 78.7% | the same stored context read again on later turns |
| Output | 19,186 | 7.2% | includes 4,563 reasoning tokens as reported, and everything the agent wrote |
| **Sum** | **266,314** | | `18 + 37,611 + 209,499 + 19,186`; input side 247,128 |

The controller's budget adds total input (including cache reads and writes) and output, so it counted exactly this sum against the 150,000 limit.

## 2. Is anything counted twice?

| Check | Result (from the raw record) |
| --- | --- |
| Cumulative versus incremental events | the host emitted **one** result event (format `json`, not a stream); the normalizer takes the last running total once. The same event repeated is not added twice (test added) |
| Per-model breakdown versus the total | `modelUsage` for the only model equals `usage`; no second model, no sub-agent (`subagent_stats.spawned = 0`), no web call |
| External CLI executions versus model calls | one CLI process (one `host_call` in the ledger). Version and login checks before it are not model calls. Inside it the host reports **21 turns** (21 model requests); the normalizer's own request count is UNKNOWN because the source does not report it, so 21 comes from `num_turns` |
| Cache read versus new content | the final turn shows a context of about 41,400 tokens (`iterations`: 39,482 read + 1,936 written + 2 new). 247,128 input tokens over 21 turns is the growing context **re-read on every turn**, not 247k tokens of distinct content |

Conclusion: the aggregation is arithmetically exact and not duplicated. It is "known tokens" as defined by the budget, not a billed quantity.

## 3. What drove it

| Question | Finding |
| --- | --- |
| System prompt and project context size | not directly observable. An upper bound from the small AH-06 planner calls (3 turns, 12,161 input tokens in total) puts the fixed per-turn overhead at roughly 4,000 tokens or less, assuming the context only grows. The extra size in P3A-1 came from what the agent read and wrote, not from the fixed overhead |
| File exploration and tool calls | **UNKNOWN**: the JSON result has no tool trace. Hypothesis: the prompt told the agent to read the inventory, the worker, the ports and an existing test first, then several edit passes (the diff to `worker.ts` is 98 insertions and 30 deletions) |
| Long command output, repeated tests | **ruled out**: the implementer had only Read, Grep, Glob, Edit and Write and no shell (no permission denials), so it ran no test and received no command output. The checks ran outside the model |
| Size of the deliverable | consistent: about 700 new or changed lines (`workerLog.ts` 207, new test 408, 128-line diff to `worker.ts`) plus reasoning explains the 19k output tokens (hypothesis, not measured per file) |
| Time | the host reports 108.8 s inside the CLI, the controller measured 185.1 s. In the earlier small calls the gap was about 1.5 s. The workspace snapshot costs about 2 s on this tree, so it does not explain the 76 s. **Cause UNKNOWN**; hypothesis: tool execution time (for example searches over the installed dependencies) that the CLI does not count |
| Real cost versus known tokens | the host's client-side estimate for this call is 0.3633 USD (list-price basis, within the 0.50 limit). Billed cost and subscription usage are UNKNOWN. Token totals must not be read as money: 79% of them are cache reads |

Confirmed causes: (1) one task of about 700 lines handed to a single call; (2) 21 turns, each re-reading a growing context; (3) a budget that counts cache reads like new tokens and is checked only between calls, so the first call could not be limited. Not caused by: duplicated events, retries, test reruns, or a second model.

## 4. All recorded calls, for comparison (known values only)

| Run | Role | Host / model | Input | Cache read | Cache write | Output | Sum | Host-reported cost | Turns |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AH-06 pilot 1 | planner | Claude Code / claude-sonnet-5-5 | 4 | 9,022 | 3,135 | 385 | 12,546 | 0.0173 | 3 |
| AH-06 pilot 1 | implementer | same | 6 | 17,626 | 3,647 | 582 | 21,861 | 0.0222 | 4 |
| AH-06 pilot 1 | reviewer | Codex CLI / model UNKNOWN | 7,350 | 43,165 | 0 | 166 | 50,681 | UNKNOWN | n/a |
| AH-06 pilot 2 | planner | Claude Code | 4 | 9,024 | 3,139 | 376 | 12,543 | 0.0172 | 3 |
| AH-06 pilot 2 | implementer | Claude Code | 6 | 17,610 | 3,642 | 629 | 21,887 | 0.0226 | 4 |
| AH-06 pilot 2 | reviewer | Codex CLI (diff in the prompt) | 6,550 | 9,600 | 0 | 49 | 16,199 | UNKNOWN | n/a |
| P3A-1 | implementer | Claude Code | 18 | 209,499 | 37,611 | 19,186 | **266,314** | 0.3633 | 21 |

Reading it: the P3A-1 implementer call is 12 times larger than the earlier implementer calls on a three-line fix. Each reviewer call was 16k to 51k known tokens; the two reviewer rows are from different runs on the same fixture, one sample each, so the drop with the diff in the prompt is not a measured effect.

## 5. Improvements, and what was done

| Idea | Status |
| --- | --- |
| Split the task | **Recommended, not code.** P3A-1 should be at least three calls of its own: (a) `workerLog.ts` plus its test, (b) wiring in `worker.ts`, (c) test additions. Each gets its own spec, write scope and success criteria. The effect on total tokens is not measured |
| Give related files, not exploration | proposal: put the 2 to 3 files that matter into the prompt (the controller already does this for the reviewer's diff). Risk: stale or missing context; to be tested in the next pilot |
| Limit useless log output | **Done for retries**: the retry prompt carries at most 12 error-looking lines (2,400 characters) per failed check, never whole logs. Full logs stay in the evidence |
| Run formatters and ordinary tests deterministically | **Done**: the trusted profile may declare `commands.fix` (a formatter run by the controller on the files the implementer changed, argv must contain `{files}` once, only allowlisted programs). Counterfactual on the preserved P3A-1 files, using copies outside the clone: Prettier flagged one file (the new test) and fixed it; the other two were already formatted. So the `format` failure was fixable with no model call; the `lint` (`no-unsafe-finally`) and `typecheck` errors are not formatter problems and need the feedback below |
| Send only structured failure causes on retry | **Done**: check id, status, exit code, reason codes, a few of that check's own error lines, and the list of files already changed (so the retry does not re-explore). The previous model's claims are never copied; tool output is labelled as data |
| Avoid repeating earlier context | partly: the retry is a new session (no persistence by design), so it must be told what was changed; done through the file list above. Session reuse would carry stale or unverifiable claims and was not enabled |
| Per-call budget control | **Reviewed, not implemented.** The installed Claude CLI offers a print-mode `--max-budget-usd` option, which would cap spend per call in dollars, not tokens. Whether it stops a call cleanly, what it returns when it fires, and how it interacts with the cache are **unverified**, and testing it needs a real call (not allowed here). Codex exposes no equivalent in this adapter. Counting cache reads separately or at a different weight is a policy decision for the owner; the 150,000 limit was **not** changed |

Reporting added: the budget usage now carries the four token parts, and a `budget_blocked` record shows them, so the next stop explains itself.

## 6. Offline verification

| Check | Result |
| --- | --- |
| New tests (`test_fixers`, 12) | formatting-only difference fixed by the trusted program and completed with no retry (before: the same change failed the format check and, repeated, ended `FAILED`); a fixer cannot turn a wrong change into a pass; a fixer writing outside the scope stops the run (`FIXER_WROTE_OUTSIDE_SCOPE`); no rerun without a new implementation; fixer definitions validated; unsafe file names never reach a program; retry prompt contains the failed check and its error line and not the previous model's claim; feedback bounded; real P3A-1 numbers add up to 266,314 from four parts; a repeated result event is not double counted; the budget stop records the parts |
| Full suite and mutation check | 310 tests pass on Windows; the new and affected suites (113 tests) pass on Linux (WSL); installer tests 69 assertions pass; mutation check **100 of 100** killed (6 new mutants for the fixer, the feedback and the token parts; two older mutants re-aimed because the new code repeats their sentences) |
| Pilot profile generator | now declares a `prettier-fix` fixer (`npm exec -- prettier --write --ignore-unknown {files}`); validated offline only; **not run**, because the preserved clone holds the rejected attempt |

## 7. Conditions to compare in the next pilot

Same task, same pinned commit, same limits (4 calls, 1 retry, 600 s, 150,000 tokens, 0.50 USD estimate), and record: calls by host; the four token parts per call; turns; whether the formatter step changed anything; which checks failed first; whether the retry fixed them from the structured feedback; wall time per step; cost estimate versus known tokens. Compare against the P3A-1 numbers above only as one prior sample; a single run cannot show a saving.

Not verified: the real effect of splitting the task, of the formatter step and of the feedback on tokens or success; whether Claude respects the feedback; any per-call limit on a real host.

## 8. Strategy review: Claude Code as the default implementer, Codex only for conditional independent review

**What exists today.** The host per role is set in the spec (`hosts`); the default is Claude Code and Codex is used only where the spec assigns it. The review step already runs **only after the independent checks and the Evidence Verifier accept the change**, so no reviewer call is spent on a change that fails its own checks (P3A-1 never reached the reviewer for that reason). `review.mode` is `conditional` (skip when every changed path matches `skipGlobs`), `always` or `never`.

**What the records say about cost.** Codex review calls were 16k to 51k known tokens (section 4); the Claude implementer call on a real task was 266k. So the reviewer is not where the tokens go, and skipping it saves little. What it buys is a second vendor and model looking at a controller-computed diff, which an implementer's own host cannot provide. Codex cost is UNKNOWN (not reported), so no saving in money can be claimed either way.

**Proposed rule (not implemented; owner decision).** Call Codex only when the checks pass **and** at least one trigger holds, otherwise record `REVIEW_SKIPPED` with the reason in the ledger:

| Trigger | Why |
| --- | --- |
| a changed path matches a profile list of sensitive paths (sandbox, cleanup, resource limits, authentication) | where a missed defect is expensive |
| the diff exceeds a size threshold (for example 150 changed lines) | review value grows with size |
| the implementer added or edited test files | guards against weakened tests, which the runner cannot see |
| a retry or a fixer changed the code after the first checks | the reviewed state differs from the first attempt |
| a required check was `NOT_RUN` (platform or approval) | the evidence is thinner than usual |

For P3A-1 the first, second and third triggers would all have applied (new test file, about 700 changed lines, `worker.ts` teardown path), so conditional calling would not have skipped it. Limits: a skipped review leaves only the checks as protection, and the completion gate must then be told explicitly that review is not required; a truncated diff (24,000 characters) makes a large change only partly reviewable, which argues for splitting tasks. Implementation would be a small addition to the spec (`review.requireGlobs`, `review.minChangedLines`) plus ledger records and tests; no real call is needed to build it, but whether a Codex review adds value on real work can only be judged in later pilots.
