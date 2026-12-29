# AH-08 Next Evaluation: Design Only (nothing here has been run)

Real model runs need a new approval. This document fixes the design so it cannot be adjusted after results are seen. When approved, the items marked **frozen at pre-registration** are committed with their SHA-256 values before the first run, as in [AH_07C_EVALUATION.md](AH_07C_EVALUATION.md).

## 1. Question

Does the AH-08 harness (D) complete the same small development task at the same quality with at least 30 percent fewer known tokens per completed task than the AH-07C harness (C), and how does it compare with plain Claude Code (A) and with plain Claude Code plus a deterministic formatter and failure feedback (A′)? The 30 percent is an exploratory target. Missing it is reported as missing; it is not a reason to change a criterion, a formula or a task after the fact.

## 2. Groups

| Group | What runs | Pinned code |
| --- | --- | --- |
| A | one Claude Code call, no harness features | scripts at the pre-registration commit |
| A′ | A, then the same controller-run formatter and the same check runner as the harness, then one retry call that receives the same structured failure feedback (failed check, class, error lines) but no context pack, review or ledger | scripts at the pre-registration commit |
| C | the AH-07C harness exactly as evaluated | `4b3ab7a3e8579ad8c8537bb9384c73efd8092a61` |
| D | the AH-08 harness | the merge or head commit of the AH-08 pull request, **frozen at pre-registration** |

A′ exists to separate the effect of deterministic steps and feedback from the effect of the rest of the harness. The harness groups also run the independent review (`risk` mode); A and A′ do not. The review's resources are counted in C and D, and its result is reported separately from "completed".

## 3. Task

**Proposed: P3A-1c, lease lifecycle events in `PreviewWorkerLoop`** (the queue part of P3A): extend the allowlisted log events with lease acquired, lease released for retry, lease renewal failed and acknowledged, and emit them from `workerLoop.ts` through an optional sink, with a new test file. It is small, independent of the AH-07C task, checkable with the existing fake queue, and does not touch the sandbox, the queue port or any SQL. Write scope: `services/preview-worker/workerLoop.ts`, `services/preview-worker/workerLog.ts` and one new test file.

- Contamination: the task text and the acceptance test are written by the same assistant that has seen the earlier outcomes; this is stated, and mitigated by freezing both before any run and validating the acceptance test against a reference implementation and against deliberate defects. P3A-1b (already solved, public as a Peephole pull request) is not reused; if the start commit contains it, that is ordinary repository context the same for every group. If P3A-1c is judged unsuitable at freezing time, the task is replaced before any run, not after.
- **Frozen at pre-registration:** the exact task text (SHA-256), the hidden acceptance test (SHA-256, validated), the start commit (Peephole `main` at that time), the write scope, the four required checks (`format`, `lint`, `typecheck`, full unit suite).

## 4. Held equal

Same start commit and a fresh clone with `npm ci --ignore-scripts` per run; same task text; same model (Claude Code default; the model name reported by each call is recorded and runs are not compared on tokens if the models differ); same tools for the agent (Read, Grep, Glob, Edit, Write, no shell); same write scope; same checks; same evaluator (the AH-08 `evaluate_clone.py` and the hidden acceptance test, run on every final tree); same limits per run: 150,000 known tokens, 600 s, at most 4 agent calls including retries (A: 1, A′: 2), at most 1 retry; subscription login only; no Codex; no paid API.

## 5. Success and measures (same definition as AH-07C)

A run **completed the task** only if: changed paths are within the scope; all four checks pass through the runner; the Evidence Verifier says `VERIFIED` for the evaluator's bundle; the acceptance test passes in full and the tree is identical before and after it; and the run stayed within 150,000 known tokens, 600 s and the call limit. A run over a limit is a failure and its resources count in full.

Per run, recorded separately and never merged into one number: known tokens with the four classes (cache reads are never subtracted); estimated cost by class (the host estimate and the stated weights); CLI executions; model requests (distinct responses, A, A′, C and D only) and tool calls; prompt, pack, retry-feedback and review-input sizes in bytes; wall time by step; manual interventions; retries and whether the retry used excerpts or fell back; review verdict; defects found by checks, acceptance and review; whether `failFast` or the stream cap acted. Values are labelled measured, estimated or UNKNOWN. Per-request figures exist only when the host output was the stream (A, A′, C and D are run that way); any figure that could not be measured is UNKNOWN and is stated per figure.

## 6. Repetitions and order

- **Stage 1 (smoke, 2 runs):** one run of D and one of A, to check the new instrumentation (retry excerpts, review gate, usage report) on the real CLI and that the task is solvable within the limits. Their results are reported but not included in the comparison if the task or an instrument has to change; if nothing changes they count as the first run of their group.
- **Stage 2 (comparison):** three runs per group, twelve in total, in a fixed interleaved order frozen beforehand (for example D, C, A′, A, A, D, C, A′, A′, A, D, C), so that time of day and cache state do not line up with one group. Each run uses a fresh clone; nothing is carried between runs.
- Size of the whole: about 90,000 to 170,000 known tokens per run was observed (A 122,849, B 171,773, C 142,283), so twelve runs are roughly 1.2 to 2 million known tokens and about 3 to 4 USD of host-estimated cost; billed cost and subscription usage are UNKNOWN. This is a large share of a subscription: the owner decides whether to run Stage 2 in one sitting or in parts.

## 7. Stop rules (frozen)

Stop all runs immediately if the CLI reports a usage or rate limit, an authentication problem or a login that is not a subscription login. Stop and report if two runs in a row fail because of a harness defect rather than the task. No run is repeated automatically; a failed run is not repaired by hand and not hidden. After Stage 1 or any stop, a further run needs a new approval.

## 8. Analysis (frozen)

For each group: the list of runs; completed count; for completed and for all runs the median and range of known tokens, estimated cost by class, wall time and manual interventions; **resource per completed task = sum of the resource of all runs of the group (failures included) divided by the number of completed runs**, shown with both numbers. The target test is `tokens per completed task of D <= 0.70 x that of C`, and the same for the cost estimate; it is also shown against A′ and A. With three runs per group a difference smaller than the spread seen between equal configurations (40 percent between two plain calls in AH-07C) is **not distinguishable** and is reported as such. No significance test is computed. Quality is compared first: a group whose completed runs pass fewer criteria than another cannot be said to save anything.

## 9. Optional separate experiment (not part of the above)

Session resume for the retry against a compact new session (two runs of each, same task, same forced first failure), measuring cache read and write of the retry. It tests the design note in [AH_08_OPTIMIZATION_DESIGN.md](AH_08_OPTIMIZATION_DESIGN.md) section 4 and needs its own approval.

## 10. Approvals this plan needs

Real Claude Code runs on a subscription login (Stage 1: 2 runs, Stage 2: 12 runs), fresh clones of the public Peephole repository outside the working repositories, a pre-registration commit before the first run, and nothing else: no Codex, no paid API, no AWS, no global setting, no merge. Resulting implementations are preserved as local branches, patches and bundles and are not merged anywhere by the evaluation.
