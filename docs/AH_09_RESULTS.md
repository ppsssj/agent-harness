# AH-09 Results

Design and frozen rules: [AH_09_PRACTICAL_VALIDATION.md](AH_09_PRACTICAL_VALIDATION.md) (committed before the runs) and [AH_09_SESSION_REUSE_EVALUATION.md](AH_09_SESSION_REUSE_EVALUATION.md). Raw data: `examples/ah09/results/`.

## 1. Implemented, confirmed, hypothesis

| Item | Status |
| --- | --- |
| AH-08 (PR #17) merged, main CI green | confirmed |
| Review-completeness gate applied before a real review (PR #82) | confirmed working: input complete, review ran |
| Independent review of Peephole PR #82 | one call: `BLOCKING_FINDINGS` (throwing clock leaks a sandbox); reproduced deterministically; **#82 not merged** |
| Session reuse (one pair, 4 calls) | resumed retry cheaper in this pair (16,589 vs 22,822 tokens) but not distinguishable from noise and the arms did not start from equal failures; **not adopted** |
| Usage accounting defect for resumed sessions | confirmed and flagged (`MODEL_USAGE_EXCEEDS_RUN_USAGE`) |
| P3A-1c task, hidden acceptance test (13 tests; reference passes, 8 defects rejected) | frozen before any run |
| C vs D, one run each | see section 2; Peephole Draft PR #83 from D |
| Savings rate, statistical superiority | **not claimed, not measurable with n = 1** |

## 2. C (AH-07C harness `4b3ab7a`) against D (AH-08 main `845d1de`), one run each

Same start commit, spec, prompt (hash `9ba7af2f...`), tools, model (claude-sonnet-5-5), limits.

| | C | D |
| --- | --- | --- |
| Controller state | `BLOCKED` (`STEP_TOKEN_BUDGET_EXHAUSTED`) | `COMPLETED` |
| Agent calls / retries | 1 / 0 started (retry was decided, then refused by the step cap) | 2 (implement, review) / 0 |
| Four checks | format, lint, typecheck pass; **unit tests fail (1 of 3,303)**, the agent's own new test "takes durations from the injected clock" | all pass (3,300 tests) |
| Evidence Verifier | FAILED (`REQUIRED_CHECK_FAILED`) | VERIFIED, tree digest `a84a620a8cebf673` equal at checks, evaluation and end |
| Hidden acceptance | 13 / 13 | 13 / 13 |
| Changed paths | in scope (3 files) | in scope (3 files) |
| **Task completed (section 5 rule)** | **no** | **yes** |
| Implementation call, known tokens (fresh/read/write/out) | 108,830 (10 / 76,318 / 22,682 / 9,820) | 91,071 (8 / 58,060 / 22,821 / 10,182) |
| Review call | not made (checks failed) | 17,014 (2 / 3,223 / 12,243 / 1,546), `NO_BLOCKING_FINDINGS`, review input complete, 0 redactions |
| Total known tokens | 108,830 | 108,085 |
| Host cost estimate | 0.1966 USD | 0.2637 USD |
| Time of calls | 132 s | 142 s |
| Model requests / tool calls (implementation) | 5 / 14 | 4 / 14 |
| Prompt bytes (implementation) | 22,553 | 22,553 |
| Manual interventions | 0 | 0 |

Both groups' ledgers and evidence are preserved. C's cost counts in full although it failed; D's cost includes the review that C never reached.

**Preserved:** local branches `experiment/p3a-1c-C` and `-D` in their clones, patches, bundles, the evaluator output (outside the repository), and `examples/ah09/results/p3a1c-per-request.json`.

## 3. The AH-08 hypotheses

1. **Retry excerpts reduce cache writes:** **unverified.** No retry ran in either group (C's was refused by the step cap before it started).
2. **A smaller prompt gives fewer tokens:** **not tested.** The first-attempt prompt was byte-identical (22,553); AH-08's size reductions act on retries and the review pack. The 17,000-token difference in the implementation calls (4 against 5 requests) comes from the model's own path, with n = 1 each and about 40 percent noise seen before.
3. **Cache-aware order improves reuse:** **not distinguishable.** The first two requests are the same in both (context 15,827 tokens, 3,807 read, 12,018 written); the later differences follow the number of requests.
4. **Compression lowers quality:** **no sign**, but nothing was compressed on the first attempt, so this is untested. D's review pack was complete (full diff of three files).
5. **Cheaper recovery from failure:** **unverified**, no recovery occurred. What C shows is a different thing: with the same 100,000 step limit, a call of 108,830 tokens made the run `BLOCKED` before a retry; the limit worked as designed and the run is a failure with its full cost.
6. **Review completeness gate:** behaved correctly in both uses (PR #82 review, D's review): complete input, no truncation, redaction count reported.

## 4. What the data does and does not say

The difference between C and D here is the outcome of one sample each. The failing unit test in C is model output (a test the agent wrote that its own implementation does not satisfy), on a path both harness versions execute identically; AH-08's changes were not exercised by it. It is **not** evidence that D is better. Equal quality was reached by D only, so no cost comparison at equal quality exists, and none is claimed.

One additional result, independent of the comparison: D's logger, dropped into the PR #82 head, makes all ten clock-failure probes behave like the no-logging baseline (allocated 1, destroyed 1, `complete` called), so it fixes the blocking finding of #82. This is a probe on one test, not a review.

## 5. Budget

Ledger at the end: 8 real calls (limit 11), 356,583 known tokens (limit 450,000; the figure includes the conservative cumulative count of the resumed session call, 331,410 by per-run figures). No call hit a limit mid-call; no UNKNOWN usage; subscription login only; no Codex, no paid API.

## 6. Approvals and decisions needed

- Peephole PR #83 (draft, from D): owner review and merge decision; it has had one AI review and no human review.
- Peephole PR #82: owner decides to accept the latent clock issue, or to rebase it on #83's logger change (no further AI review was approved).
- Whether to spend more calls on repeats (see roadmap).

## 7. Roadmap proposal (nothing here is started)

1. **Repeat C/D (same task, 3 to 5 runs per group)** before any claim about AH-08: the first run cannot separate harness effect from model variance. About 100,000 tokens per run.
2. **A forced-retry variant** (a task whose first attempt is likely to fail one check) to test hypotheses 1, 3 and 5, which this run could not reach. A′ (a smaller task) before A (the full 1.2 to 2M token experiment, not run).
3. **Per-step token limit review:** 100,000 for implementation stopped C at 108,830; decide whether the limit or the task size is wrong (a policy change needs your approval).
4. **Session reuse:** only after per-run accounting and evidence recording are implemented; test again with equal failures.
5. **Project context providers, task splitting, model routing, continuous cost telemetry:** each only after the repeat data shows where the cost is (cache writes and output were 94 to 99 percent of the cost in AH-08 data).
6. **Parallel plan:** Peephole P3 observability (PR #83, then #82) continues on its own track; harness validation uses a separate budget and clones.

## 8. Portfolio-usable, objectively evidenced

- Deterministic evidence verification: a run is VERIFIED only when the runner's evidence is bound to the final tree digest (D: one digest at checks, evaluation and end).
- Risk-based review routing with a completeness gate: review mandatory on the worker path and on tests, input checked complete before the call.
- Automatic failure detection: C's failing check was found and classified without human input, and the budget stopped the run instead of spending further.
- Real project application: a defect (sandbox leak under a throwing clock) found by an independent review and reproduced; a fix candidate produced under the harness and offered as a draft PR with its limits stated.
- Accounting defect found by measurement (resumed sessions report whole-conversation totals) and guarded by a warning, a test and a mutant.

No productivity or savings figure is claimed.
