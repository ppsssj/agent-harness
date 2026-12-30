# AH-12 Q3 unit 1: first real Cogic implementation with Agent Harness

Raw data: `examples/ah12/results/` (workflow ledger and evidence, the corrected re-check, the review, the acceptance run, both profiles, the spec, the budget ledger, the two produced files). Product change: Cogic draft PR [#118](https://github.com/ppsssj/Cogic/pull/118) (new files only, base `feat/post-study-preparation` `d49af85`, not merged). This is **one run of one small task**. Nothing here is a general saving or a general success rate.

## Outcome

| Item | Result | Status |
| --- | --- | --- |
| Module `src/shared/jsxPropsProjection.ts` and its test (149 and 59 lines) | written by the implementer in the first call | observed |
| eslint (`src`), `tsc --noEmit`, compile, own tests (4) | PASS, in the workflow (lint, typecheck) and again deterministically with the corrected profile (all four) | observed |
| Frozen hidden acceptance suite | **15 of 15**, clone tree unchanged | observed |
| Independent read-only review (1 call) | `NO_BLOCKING_FINDINGS`; tests called thin (not blocking) | observed |
| Analyzer, `GraphPayload`, protocol, renderers, Inspector | no change (`git diff` lists exactly the two new files) | observed |
| Frozen v0.3.0 (`b17213f`), original Cogic checkout, `cogic-v030` | unchanged (tag, branch head and `git status` re-read) | observed |
| **Workflow controller verdict** | **FAILED** (both attempts), see "Harness defect" | observed |
| VS Code host suite (`npm test`), webview lint, visual check, format check | **not run** (no formatter exists in Cogic) | NOT VERIFIED |

The code is judged good by the acceptance suite and the review. The controller did **not** report success: its two verifications failed for a reason in the harness profile, and the corrected checks were run outside the controller. A run that ends `FAILED` is reported as `FAILED`.

## Harness defect (kept apart from the product change)

- **Symptom:** `compile-u1` and `unit-tests` failed in both attempts although the code was correct.
- **Root cause (evidence: `workflow-evidence/.../compile-u1.stderr.log`, `unit-tests.stdout.log`):** the profile passed the output directory as `C:\dev\harness-runs\ah12-q3u1\build`. On Windows the sequences `\a` and `\b` reached `tsc` and `mocha` as a BEL and a backspace (`C:\dev\harness-runs\u0007h12...`, `C:/dev/harness-runsh12-q3u1uild`). The path was mangled. Forward slashes (`C:/dev/harness-runs/ah12-q3u1/build`) avoid it; the corrected profile v0.2.1 then passed all four checks.
- **Where the fault lies:** my profile (a path style the runner accepts but a Windows shell layer rewrites). The runner's argument validation does not catch it. Not fixed in the runner in this change; to do: reject or normalise backslashes in an argv element, with a test.
- **Cost of the defect:** the controller treated the failure as a code failure and spent the single retry: a second implementer call (38,573 known tokens, no file changed) that could not fix anything. The same defect made the review call impossible inside the controller: it skips the review when the verifier already fails (`VERIFIER_ALREADY_FAILING_NO_REVIEW_SPENT`, by design).
- **Other harness observations:** (1) the retry fell back to the full context pack (`NO_LOCATION_PRINTED_BY:compile-u1,unit-tests`) because these failures printed no file location, so the AH-10 excerpt retry was **not** exercised. (2) The review ran through the AH-09 review script outside the controller's ledger, with the same budget file, so the review is not part of the run's `FAILED` record.

## Budget and enforcement

Approved scope: 3 calls, 170,000 known tokens (cache reads included), 600 s, subscription auth only, no Codex, no paid API.

| Limit | Result | How it is enforced |
| --- | --- | --- |
| Calls | 3 of 3 (2 implement + 1 review) | exact, before every call |
| Known tokens | **125,195** of 170,000 | **between calls only**; the stream cap stopped a call mid-way on the input side only. A single call could have exceeded it; none did |
| Wall time | the controller part took 2 m 22 s; the review 14 s; far under 600 s | remaining time passed to each call as its timeout |
| Auth | `claude.ai` subscription; no API-key variable present; Codex not used | preflight |

## Usage (host-reported, three calls)

| Call | Requests | Tool calls | Fresh input | Cache read | Cache write | Output | Known total | Host cost estimate (USD) | Time |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Implement 1 | 4 | 6 (Glob 2, Read 2, Write 2) | 8 | 50,940 | 17,783 | 4,456 | 73,187 | 0.1208 | 76.3 s |
| Retry (no change made) | 2 | 1 (Grep) | 4 | 23,970 | 13,594 | 1,005 | 38,573 | 0.0668 | 13.3 s |
| Review | 1 | 0 | 2 | 3,223 | 8,600 | 1,610 | 13,435 | 0.0508 | 13.9 s |
| **Total** | 7 | 7 | 14 | 78,133 | 39,977 | 7,071 | **125,195** | **0.2384** | |

Model `claude-sonnet-5-5`. Costs are the host client's estimate, not billing (subscription). No usage was UNKNOWN.

Prompt and pack: implementer prompt 18,901 bytes with a Context Pack of 14,630 bytes (`protocol.ts`, `graphMerge.ts`); retry prompt 29,179 bytes with a 22,163-byte pack (full pack plus failure feedback); review pack 8,057 bytes (diff and the two new files).

Without the profile defect the retry and its 38,573 tokens would not have happened; with the single run no claim is made about what a clean run costs beyond the first call's 73,187 tokens.

## Manual interventions

Recorded owner approval of the real call (1, from the AH-12 request); the profile and spec were written by me beforehand. After the controller failed: a deterministic re-check with the corrected profile, the hidden acceptance run, a local commit in the clone, the out-of-controller review, the push and the draft PR (6 manual steps, none of them edited the produced code).

## Deviations from the frozen AH-11 material (recorded, not silently re-frozen)

1. `task.py` lists `src/webview/Inspector.tsx` and `src/analyzer/analyze.ts` as context files. The first path does not exist (the Inspector is `webview-ui/src/components/Inspector.tsx`) and both files are far larger than the 16,000-byte per-file limit. The run used `src/shared/protocol.ts` (the types) and `src/shared/graphMerge.ts` (a small neighbour for style). `TASK_TEXT` was used unchanged.
2. `task.py` lists a `format` check. Cogic has no formatter; ESLint is the only style gate. The corrected profile lists lint, typecheck, compile-u1, unit-tests; the host suite and webview lint are excluded.
3. The Cogic profile used was a derived, restricted profile (v0.2.0 as run, v0.2.1 corrected), approved for this run only; the AH-11 DRAFT profile in the repository was not changed.
4. `FREEZE.json` still verifies (7 files). The review request `examples/ah11/q3u1/review_task.py` was written before the review call and is not in the freeze.

## Reuse: project-specific versus general (Peephole comparison)

- **Reused unchanged from earlier work (Peephole-era):** controller and ledger, budget with stream cap, context pack, approval gate, evidence runner and verifier, Claude host adapter and usage reporting, the review script, the independent acceptance runner pattern, the budget ledger file.
- **General additions in AH-11 used here:** the Mocha summary parser (first real use: it parsed the mocha output; both mismatched-path failures were reported as failures, not zeros).
- **Project-specific for Cogic:** the profile (commands, scopes, protected paths), the spec, the task text, the hidden acceptance test, the review request, and the checking commands. About one profile and one spec were written; no harness code was changed for Cogic.
- **Not reused or not exercised:** the excerpt retry (fell back to full), the Peephole evidence kinds (`job-results`, `residue`, measurements), the heavy host test.

## What is not claimed

No saving or cost comparison, no general success rate, no claim that the produced module is wired into the product (U2 to U5 are not done), no claim about the VS Code host suite or visual behaviour.

## Erratum (found in AH-13; the raw data in `examples/ah12/results/` is unchanged)

The section "Deviations from the frozen AH-11 material" says the run used `src/shared/protocol.ts` and `src/shared/graphMerge.ts` as context. **`graphMerge.ts` was not in the Context Pack.** The pack manifest of the run (`workflow-state/.../ledger.jsonl`, event `context_pack`) records `src/shared/graphMerge.ts: included false, skipped NOT_TEXT`: the file contains NUL bytes (found again in AH-13), the pack refuses such a file, and nothing in the controller reported it. The pack held `protocol.ts` only (14,630 bytes agree with that). The implementer still produced a module that passed the 15 acceptance tests, so the missing style neighbour did not decide the outcome, but the statement in this document was wrong. AH-13 adds a preflight that refuses a context file the pack cannot include (`CONTEXT_FILE_UNUSABLE`), see [AH_13_RETRY_PREFLIGHT.md](AH_13_RETRY_PREFLIGHT.md).
