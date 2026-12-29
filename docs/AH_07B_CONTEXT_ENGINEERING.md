# AH-07B Context Engineering, Token Efficiency and Workflow Optimization

Scope: PR #13 (P3A-1 record and the empty-log fix) and PR #14 (AH-07A analysis, fixers, structured retry feedback) are open Draft PRs with green CI; this work is stacked on #14 and is not merged. The failed P3A-1 run and its raw records were kept unchanged. This document adds only what AH-07A left open; the arithmetic of the 266,314 tokens is in [AH_07A_TOKEN_INVESTIGATION.md](AH_07A_TOKEN_INVESTIGATION.md).

## 1. Gaps left by AH-07A, and what closes them

| Question | AH-07A answer | What is still UNKNOWN, and how this work reduces it |
| --- | --- | --- |
| CLI executions vs model calls | one CLI process, 21 turns | A turn is one model request; the CLI result reports `num_turns` only. The adapter can now ask for `stream-json`; `trace.py` summarizes the raw stream afterwards (responses, tool calls by name, tool-result sizes, context size per response). The stream's real shape was never observed in this project, so the summary reports UNKNOWN for anything it cannot find |
| System and user prompt size | prompt about 3,900 characters (about 1,000 tokens); fixed overhead estimated at 4,000 tokens or less | the controller now records the prompt size of every call in bytes (`promptBytes`) |
| File exploration and tool execution | UNKNOWN | measured from the stream in the next real run (tool calls by name and the size of what they returned) |
| Command and test output | none entered the context (no shell) | unchanged; the retry feedback is bounded |
| Repeated context | cache reads, 21 re-reads of a growing context | cannot be removed by the controller; it can only make the context smaller or the number of turns lower |
| Duplicate counting | none found | a message that the host splits into several events is counted once in the trace; the usage report re-adds the four parts and must equal the host total |

## 2. Techniques: what applies here

| Technique | Applies how | Status | Expected effect (hypothesis, not measured) | Risk |
| --- | --- | --- | --- | --- |
| A. Selective loading: related files | `context.files` in the spec: the controller reads the named files (relative, text, no secret-looking names, secrets redacted, size capped, SHA-256 in a manifest) and puts them in the prompt | **implemented** (`contextpack.py`) | fewer exploration turns; each turn re-reads a context that now holds the needed files | a wrong or missing file misleads the agent; truncated files; the pack itself is re-read every turn, so a large pack costs more than it saves |
| A. Selective loading: diff for the reviewer | the reviewer gets a controller-computed diff plus the full text of new files (`git diff HEAD` never lists new files; the earlier reviewer prompt would have skipped them) | **implemented**, defect found and fixed | a review without exploration | a diff cap (24,000 characters) hides part of a very large change |
| A. Avoid whole-repository search | prompt tells the agent the files are included and that it need not search | implemented in the prompt only; not enforced (the agent keeps Read, Grep, Glob) | fewer turns | the agent may ignore it; removing the tools would stop legitimate lookups |
| B. Compress test results and error logs | failed checks are summarized to check id, status, exit code, and at most 12 error-looking lines (2,400 characters) per check | **implemented in AH-07A** | smaller retry prompt | a relevant line may not look like an error; originals stay in the evidence |
| B. Remove repeated project description | the pack carries only task files; project rules the agent needs are stated once in the task prompt | applied to the pilot prompt | small | none known |
| B. Pass only needed state between steps | retries receive the failed checks and the changed-file list; the previous model's claims are never passed | implemented in AH-07A | small | none known |
| C. Reuse rules | rules sit in the task prompt, not in repeated exploration | applied to the pilot prompt | small | none known |
| C. Session resume vs new session | not adopted: the adapter forbids resuming a session (`--resume` is blocked on purpose) and a resumed session carries unverified claims. Whether resume would cut tokens is **unknown**: cache hits depend on the prefix being identical and on the cache lifetime (the one observed write used a 1-hour cache). A cheaper context pack is the safer lever | not implemented | unknown | stale or wrong prior claims; loss of independence for a reviewer |
| D. Deterministic preprocessing | file list and changed files (Git, hashes), formatting (fixers), test execution and failure identification (runner), usage statistics and report numbers (`workflow usage`, SHA-256 in the bundle) | **implemented** (fixers and runner earlier; `workflow usage` now) | removes whole classes of model turns | a fixer rewrites files, so it is scope-checked and logged |

## 3. Model and host routing

| Rule | Status |
| --- | --- |
| Claude Code is the default implementer; Claude Code in a fresh, independent session is the default reviewer | supported by the spec today (`hosts`); each Claude call is a separate session with no persistence, and the reviewer is told nothing of the implementer's statements. It is independent of the implementation context, not of the vendor |
| Codex only for a cross-vendor check of a high-risk change | supported (`hosts.reviewer: codex`); not used in the pilot. The earlier experience that Codex use felt fast on the subscription is **not** treated as evidence: Codex reports no cost, and no comparison was run |
| Simple verification by ordinary programs | already so (runner, verifier, fixers) |
| No reviewer call on a failing change | already so: the review is skipped when the verifier already fails |
| Limited retries by failure type | one retry (budget); retry text names the failed checks. Different retry limits per failure type were **not** added: there is not enough data to choose them |
| Never skip a review of risky work for cost | new review mode `risk`: the review is **mandatory** when a changed path matches a sensitive glob, a test file changed, the diff is large or cannot be measured, a retry or a fixer changed code, or a required check did not run; it may be skipped only when none applies, and the skip is recorded with its reason. A spec in `risk` mode must declare at least one trigger (otherwise use `always`) |
| More agents do not mean more quality | no agent was added; the number of roles is unchanged |

## 4. Budgets: which can be enforced

| Budget | When it is enforced | Mechanism |
| --- | --- | --- |
| Agent calls, retries | before every call, exact | controller counts |
| Wall time | during a call: the call gets the remaining time as its timeout and its process tree is killed | adapter timeout |
| Prompt size (bytes) | before the call, exact: the controller builds the prompt | `maxPromptBytes` (new) |
| Total known tokens | **after** a call, before the next | `maxTokens` |
| Output tokens, uncached input (fresh input plus cache writes), per-step tokens | after a call, before the next | `maxOutputTokens`, `maxUncachedInputTokens`, `stepMaxTokens` (new). Cache reads stay in the total and are not subtracted anywhere |
| Cost estimate | after a call | `maxCost` with a stated source (host estimate or price table) |
| Actual billed cost, subscription usage | not observable (UNKNOWN) | none |
| Tokens inside one call | **not enforceable here**. The documented `--output-format stream-json` could in principle let the controller watch usage and stop the process, but no real stream sample exists in this project, so whether per-message usage appears and how reliable it is are UNKNOWN. The CLI also has `--max-budget-usd` (dollars per call); its stop behaviour is unverified because testing it needs a real call. There is no turn-limit option in the installed Claude CLI, and none in the Codex adapter |

All of these keep the old rule: usage that is UNKNOWN is never counted as zero, and with the default `onUnknownUsage: block` the next call is refused. Each cap has its own UNVERIFIABLE reason.

## 5. Comparison experiment design (not run; needs separate approval)

Groups: **A** plain Claude Code, one session, the same task text and the same checks run by a person-free script after it finishes; **B** the earlier harness (P3A-1 configuration: no pack, Codex reviewer, no fixer, reason-codes-only retry); **C** this optimized harness.

Fixed for all groups: the same starting commit and a fresh clone, the same task specification, the same model setting (the model name is recorded; where the CLI chooses its default, the version is recorded too), the same required checks (`format`, `lint`, `typecheck`, `unit-tests`), the same completion definition (all four pass at the final tree, the evidence verifier says VERIFIED where a verifier exists, and the write scope was respected), the same limits (calls, wall time), and the same person-free rule (any manual step is counted).

Measured per run: success; required checks passed; total known tokens and its four parts (from the host result; for group A from the CLI's own result); number of model turns and CLI executions; wall time; manual interventions; defects found (by the checks, by the reviewer, by later inspection); retries; host cost estimate; resources used by failed runs are counted in full; and **resource per successful task** (total of all attempts divided by the number of successes, reported with the count, never as a percentage from one run).

Rules: no saving is stated when the task, the model, or the success definition differs; one run per group is an anecdote, not a distribution (three or more per group would be needed before any spread is shown, and subscription usage limits that); group A cannot have a harness-independent verifier unless the same script is run on its final tree.

## 6. First real pilot: what is decided before it runs

Task P3A-1a (the first third of P3A-1): create `services/preview-worker/workerLog.ts` and `tests/previewWorkerLog.test.ts`, with the exact contract in the generated spec (the same fields, clocks, allowlists and sink rules as the P3A-1 task, without touching `worker.ts`). Not directly comparable with the 266,314-token run, because the scope is a third of it; no saving rate will be computed.

Configuration: dedicated fresh clone at the pinned commit `ebf08c8`; pilot-scoped profile (same four required checks, `prettier-fix` fixer, implementer write scope the two files); Claude Code as implementer and as independent reviewer (no Codex); `risk` review mode (it is expected to trigger, because the path and a test file are sensitive); context pack of one example test; stream output for the trace; limits 4 calls including retries, 1 retry, 600 s, 150,000 known tokens, 0.50 USD host estimate, 40,000 output tokens, 60,000 uncached input tokens, 100,000 tokens for the implement step, 60,000 for review, prompt cap 40,000 bytes; subscription login only; unknown usage blocks.

**Success criteria, fixed before the run:**

1. final state `COMPLETED` decided by the controller;
2. `format`, `lint`, `typecheck` and `unit-tests` all `PASS` from the runner at the final tree, and the Evidence Verifier `VERIFIED` bound to the run and the pinned commit;
3. the implementer changed only the two files in its write scope, with no policy violation, and no existing file was modified;
4. an independent Claude review ran and ended `NO_BLOCKING_FINDINGS` (a blocking finding that the one retry fixes is also a success);
5. known tokens at most 150,000, calls at most 4, wall time at most 600 s, and none of the finer caps hit;
6. a contract inspection against the prompt (listed names, allowlisted fields, no secret in logs, clamped durations, swallowed sink errors), recorded as a manual reading and not as verifier evidence.

If any of 1 to 5 fails, the run is a failure and its resources count in full. No second run is started automatically.

## 7. Results

(Filled after the run.)
