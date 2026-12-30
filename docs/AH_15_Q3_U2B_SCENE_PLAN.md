# AH-15: the second U2b call, `scene.ts` only (plan, pre-run report, what can and cannot be enforced)

Frozen before the call. Option A of the AH-14 report, chosen by the owner, without simply raising the budget. The analysis of the first call is `AH_15_TOKEN_ANALYSIS.md`.

## What is reused, what is asked

Reused unchanged and not asked again: `src/shared/jsxPropsEdgeLabel.ts`, `CanvasPane.tsx`, `model.ts` (commit `54232a9` on the work branch of the scratch clone; file hashes and the diff were checked against the saved AH-14 patch: identical after line-ending normalisation; `scene.ts` is untouched). Their verification is reused: all required checks PASS and the 19 hidden pure tests (19 of 19). The frozen AH-14 pre-registration (task text of the first call, 19 + 17 acceptance, reference, 25-defect validation, profile 0.4.0-q3b, tools) is reused and still verifies (`examples/ah14/q3u2b/freeze.py --check`: OK).

Asked: only the drawing in `webview-ui/src/webgl/scene.ts` (rule flag and its sync, one more label spec through the existing placement, `propsLines` for the diagnostic). No test is asked: the module's own unit-test file was not written by the first call (see "Known gap").

## How the cost is kept down

| Cause found in the first call | Counter |
| --- | --- |
| 5 of 8 responses were searches for where to wire `CanvasPane.tsx` | `CanvasPane.tsx` is not in scope; only `scene.ts` is, and its needed ranges (13 ranges, 27,893 bytes, exact line numbers, file unchanged) are in the pack |
| each response re-sends about 24,000 tokens | the prompt (4,445 bytes) tells the model to make all edits in one response, two at most, and not to search; the edits are listed with line numbers |
| the guard fires after the crossing response | see below |

## What can be enforced, and what cannot

| Limit | Enforcement |
| --- | --- |
| calls | exact: 2 (one implementation, one review); **no retry** (`maxRetries` 0) |
| wall time | 900 s for the controller part, 420 s for a host call |
| known tokens | **between calls**: the next call is refused when the total is reached or when a call's usage is UNKNOWN. **During a call**: a stop once the input side of the completed responses reaches the workflow total, checked about twice a second, only after a response has been seen; output tokens are ignored |
| what is not enforceable | a single call can exceed the cap by up to the context of one response (observed: 47,228). The first call went 45,285 (18 %) over. The stop cannot prevent the cost of the crossing response, and a stopped call reports no final usage |

Therefore the workflow total is **200,000** (not 250,000): cap plus one possible overshoot of about 50,000 stays inside the owner's 250,000. The review runs only if the remaining total allows; otherwise it is run separately with the true cumulative ledger, still inside 250,000. A call whose usage is UNKNOWN or that exceeds the budget ends the work: **no further AI call**.

## Acceptance (frozen earlier, unchanged)

The hidden pure suite (19) and the hidden screen acceptance (17 checks, `examples/ah14/q3u2b/visual/acceptance_ui.mjs`), then the Before/After geometry comparison, frame time with the limits recorded in `AH_14_Q3_U2B_PLAN.md`, and the real-screen evidence listed there, all through the Playwright harness. A failing UI check is classified before anything is changed: **product defect** (the check is right and the product wrong), **tool defect** (the check is wrong: the unit-test side is validated by 25 defects, the screen side only on the unmodified product, so its positive path is the part most likely to be at fault), or **environment**. A tool defect is fixed in the tool and recorded as a deviation; a product defect is reported and is not patched by hand.

## Pre-run report

| Item | Value |
| --- | --- |
| Target | `scene.ts` only |
| AI calls | 1 implementation, at most 1 review, no retry |
| Known tokens | owner 250,000; workflow total 200,000 for the reason above |
| Time | 900 s |
| Pack | 27,893 bytes, 13 line ranges; prompt 4,445 bytes |
| Auth | Claude Code subscription only; no Codex; no paid API |
| Verification | eslint, webview eslint, `tsc`, compile, mocha, `build:all` (required); `host-tests` optional and approved |
| Research impact | none; nothing is merged before the owner has seen the screen |

## If it stops again

No further call. The cause and the partial work are reported. Finishing `scene.ts` in an ordinary Claude Code session (outside the harness) can then be considered, with the owner's decision, and would be recorded as outside the harness.

## Known gap

The first call wrote the module but not `src/test/jsxPropsEdgeLabel.test.ts` (it was stopped first). The hidden suite verifies the module (19 of 19) but is not in the Cogic repository. Proposal for later, with the owner's consent: once the unit is accepted, add that suite (it is validated against 25 defects) as the repository's test of the module.
