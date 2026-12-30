# AH-13 Q3 U2a: first run with the preflight harness

Raw data: `examples/ah13/results-u2a/`. Product change: Cogic draft PR [#119](https://github.com/ppsssj/Cogic/pull/119) (new files only, base `feat/post-study-preparation` `77d64a6`, not merged). One run of one small task: no saving, cost or success rate is claimed from it.

## Outcome

| Item | Result | Status |
| --- | --- | --- |
| `src/shared/jsxPropsLabel.ts` (68 lines) and its test (70 lines, 5 tests) | written by the implementer in the first call, no retry | observed |
| eslint, webview eslint, `tsc --noEmit`, compile, mocha on `jsxProps*` (9 passing) | PASS, evidence `VERIFIED` (profile 0.3.1-q3, run outside the controller, see below) | observed |
| Frozen hidden acceptance suite | **15 of 15**, clone tree unchanged | observed |
| Independent read-only review (1 call) | `NO_BLOCKING_FINDINGS` | observed |
| Analyzer, `GraphPayload`, protocol, renderers, Inspector | no change (`git diff` lists the two new files) | observed |
| Frozen v0.3.0, defaults, research material | untouched | observed |
| **Workflow controller verdict** | **FAILED**: `APPROVAL_DENIED:heavy_host_test` after the implementation call | observed |
| VS Code host suite, any screenshot | not run (nothing is drawn yet) | NOT_RUN |

## Why the controller says FAILED (a profile design error of mine, not a code fault)

Profile 0.3.0-q3 listed `host-tests` (the VS Code suite, `heavy`) among the verification commands, as an optional check. A heavy command raises an approval gate on every run whether or not it is required, and the gate asks after the implementation call. I denied it on purpose: it was outside the approved scope, it opens a real VS Code window on the user's screen, and it is not a check of this unit. A denied gate ends the run `FAILED`. AH-12 had no heavy command in its profile, so this did not happen there. Profile 0.3.1-q3 no longer lists `host-tests`; the host suite is run on its own, with its own approval. Because the run stopped there, the controller never ran the checks or the review: the checks were run afterwards with `workflow checks` and the corrected profile, and the review with the AH-09 review script, exactly as in AH-12. The FAILED record stays FAILED.

What the AH-13 preflight did: the real spec passed it (no finding); the context pack held both files (`jsxPropsProjection.ts`, `traceSteps.ts`, 6,905 bytes), unlike AH-12 where `graphMerge.ts` was silently left out.

## Budget and usage (host-reported, subscription)

Approved: 3 calls, 170,000 known tokens (cache reads included), 600 s, subscription only.

| Call | Requests | Tool calls | Fresh input | Cache read | Cache write | Output | Known total | Host cost estimate (USD) | Time |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Implement | 4 | 4 (Glob 1, Read 1, Write 2) | 8 | 38,924 | 11,336 | 2,915 | 53,183 | 0.0784 | 167.0 s |
| Review | 1 | 0 | 2 | 3,223 | 7,659 | 1,895 | 12,779 | 0.0499 | 16.7 s |
| **Total** | 5 | 4 | 10 | 42,147 | 18,995 | 4,810 | **65,962** | **0.1283** | |

2 of 3 calls, 65,962 of 170,000 tokens. Enforcement is the same as before: calls exact, tokens checked between calls (a call can exceed the cap; none did), wall time passed to each call. Prompt 10,534 bytes. No usage was UNKNOWN. Model `claude-sonnet-5-5`. Costs are the host client's estimate, not billing. The implementation call took 167 s against 76 s for AH-12's (different task; no conclusion drawn).

## Manual steps

Approval of the real call (1, from the owner's AH-13 message), denial of the heavy gate (1), then: deterministic re-check, hidden acceptance run, local commit in the clone, review, push, draft PR. None edited the produced code.

## What the reviewer said that matters next

- A row of the label shows only the most common value of a prop; the number of other values is `variants` and the row text has **no visible marker**. It is within the contract and not a defect of U2a, but a renderer that draws only `text` would present one value as if it were the only one. **U2b must draw the `variants` information** (see `AH_13_Q3_U2B_SCOPE.md`). The owner's requirement: values that differ between use sites are never merged into one.
- The module's own tests miss: the 24/25 character boundary, Korean and mixed text, `react-version-dependent`, order by code unit, a positive custom limit, `variants` for values that differ only in kind, no-mutation. The hidden suite covers them; the module's own tests could be extended later.

## Reuse

Everything came from the existing harness: controller, ledger and budget, context pack and its new preflight, approval gate, evidence runner and verifier, the review script. New for Cogic: the profile (two versions), the spec, task text, acceptance test, review request. No harness code was changed for this run (the input-device approval action is a separate PR, #24).
