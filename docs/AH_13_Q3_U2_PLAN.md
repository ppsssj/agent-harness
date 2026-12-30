# AH-13 Q3 U2: props in the detail zoom (plan, acceptance freeze, visual evidence rules)

Status: **prepared, not run.** No AI call has been made for U2. Cogic PR #118 (U1, the pure projection) is merged into `feat/post-study-preparation` (`77d64a6`); frozen v0.3.0 (`b17213f`), `main`, the survey build and the research material are untouched.

## What the product does today (read from the code and seen on screen)

- The default renderer is **WebGL (PixiJS)**; React Flow is the legacy renderer and the fallback when WebGL cannot start (`src/shared/canvasRenderer.ts`). The first renderer unit is therefore the WebGL path, not React Flow.
- Edge labels and badges of the WebGL scene are painted by `paintEdgeLabel` / `paintEdgeLabelLines` in `webview-ui/src/webgl/scene.ts` and placed by `src/shared/edgeLabel.ts` (route position, obstacle avoidance, leader lines, a two-line form for `a <- b` labels). The Inspector shows props in `JsxPropsList` (`webview-ui/src/components/Inspector.tsx`, line 287); the analyzer already supplies `GraphEdge.jsx.sites[].props`.
- The real VS Code Extension Development Host was started with the built extension and the fixture workspace; the WebGL graph, the `Detail` view and wheel zoom were observed (images in `examples/ah13/visual/evidence/`, see below).

## Units

| Unit | Content | Status |
| --- | --- | --- |
| U1 | `projectJsxProps`, pure | **merged** (PR #118) |
| **U2a** | `src/shared/jsxPropsLabel.ts`: the rows a graph label shows (limit 3, "+N more", key excluded, values cut at 24 characters, unknown spread flag) | **acceptance test frozen; AI run awaiting owner approval** |
| U2b | WebGL detail label: draw the U2a rows on JSX relations at the detail zoom, through the existing label placement | not specified yet: needs U2a and a design review of the real screen |
| U3 | the same for the React Flow renderer | after U2b |
| U4 | Inspector parity (same names and values, full list) | after U2b; Inspector behaviour is kept unless parity needs a change |
| U5 | evidence: Before/After, frame time | per visual unit, see below |

Splitting U2a from U2b keeps each AI call to one small, independently checkable thing (a pure module with a hidden test), and it keeps every visual decision out of the AI run until the owner has seen a real screen.

## Provisional design values (NOT confirmed by the survey, NOT final)

3 rows per label; "+N more" for the rest; a row is `name=value` cut at 24 characters with "…"; `key` is not shown; a spread of unknown content is flagged; children are a flag, not a row; most-used props first. Count, position, colour and spacing are all **temporary**: the owner decides them after seeing the real screen. They are named constants in U2a so that changing them is a one-line change, and the Inspector keeps the full list.

## U2a acceptance (frozen)

- `examples/ah13/q3u2a/acceptance.test.ts`: 15 hidden tests, run outside the clone by `run_acceptance.py` (clone tree must stay unchanged). It uses the real U1 `projectJsxProps` as input.
- Validation of the test itself, done before the freeze: the reference implementation passes 15 of 15; of 20 deliberate defects **19 are rejected and 1 survives as an equivalent defect** (`empty value text invented`: the branch is unreachable, because a prop that exists in a projection always has at least one value). Record: `examples/ah13/q3u2a/validation-result.json`. One defect of the test itself was found and fixed by this validation (a 30-character expected row that the 24-character rule rightly cuts).
- Required checks (profile `profiles/cogic/profile.v0.3.0-q3.json`): lint, webview lint, `tsc --noEmit`, compile to a build directory outside the project, mocha on the compiled `jsxProps*` tests (the module's own tests and U1's). **No format check exists in Cogic and none is claimed.** The VS Code host suite is listed as a heavy check, needs its own approval and is `NOT_RUN` otherwise; it ran once before the U1 merge: 669 passing.
- The profile was dry-run on the reference implementation without any AI: all five required checks PASS, evidence `VERIFIED`, `host-tests` `NOT_RUN`.
- Preflight on the real spec: no finding. The same preflight refuses the context list of the AH-11 task (a path that does not exist, a 119 KB file) and the AH-12 `graphMerge.ts` (NUL bytes).

## Pre-run report for U2a (owner approval requested; nothing runs before it)

| Item | Value |
| --- | --- |
| Target | new `src/shared/jsxPropsLabel.ts` and its test only; no analyzer, `GraphPayload`, renderer or Inspector change |
| Expected AI calls | 1 implementation, at most 1 retry, 1 review: at most 3 |
| Token budget | 170,000 known tokens (cache reads included), 600 s. One implementation call of the same kind cost 73,187 tokens in AH-12 and one review 13,435 (single observations, no guarantee). The budget is enforced between calls; a call can exceed it, the stream cap stops a running call on its input side only |
| Auth | Claude Code subscription only; no Codex; no paid API |
| Review | required (a new shared module that both renderers will read) |
| Verification time | `tsc` 5 s, lint 5 s plus 5 s, compile 6 s, mocha 2 s, acceptance under 1 minute |
| System load | low |
| Research impact | none (new files on a work branch of the development branch) |
| Retry | the AH-10 excerpt retry when a check prints locations, otherwise the full pack; a check that cannot start no longer burns the retry (AH-13 fix, PR #22 — **U2a should run only after #22 is merged**) |
| Approval | the AH-13 request approved one run of the first renderer unit; U2a is a preparatory pure unit, so a fresh yes from the owner is asked before it runs |

## Visual evidence rules (every unit that changes what the user sees)

A unit that changes the screen is **not complete** on tests alone. It needs, from the real Extension Development Host (never a mock-up or a generated image): Before and After screenshots with the same code, the same layout and the same zoom; zoomed-out and zoomed-in views; the Inspector next to the graph; a short recording of real zoom and navigation; a check of label overlap, cut-off text and edge readability; confirmation that layer pinning and the Alt and Ctrl zoom still behave as before. Image paths go into the report. Anything not done is reported `NOT_RUN`. The owner reviews the real screen before the design is final, and **no visual change is merged into the development branch before the owner approves it.**

State of the evidence tooling (this change): `examples/ah13/visual/` holds the fixture workspace (five components, a spread, repeated uses, children), `launch_host.mjs` (starts the real host with the built extension), `host-runner.cjs`, and `win.ps1` (fixes the window at 1600x900, captures it, sends clicks and wheel input). Five real screenshots are in `examples/ah13/visual/evidence/`: host with the Cogic panel, file-level graph, depth-2 graph with five file cards, the `Detail` view, and a wheel zoom. **The formal Before/After set, the zoomed-in/zoomed-out pairs, the GIF and the overlap check are NOT_RUN**: there is no visual change yet to compare, and the wheel-zoom automation became unreliable at the end of the session (input stopped taking effect; a reset to a known zoom was not found). A reliable zoom reset (or setting the zoom through the extension's own message) has to be solved before the first Before/After capture. ffmpeg and PIL are available for the GIF.

## Frame-time tolerance (recorded before any measurement)

Measured on this PC only, never compared with the lab PC numbers. Same fixture, same window size, same scripted pan and zoom sequence, Before and After in alternating runs, at least 5 runs each. Proposed limits (the owner may change them before the first measurement): median frame time After <= Before + 10 %, 95th percentile After <= Before + 15 %, and no frame over 50 ms that Before did not also have. A result outside the limits is reported as a regression, not averaged away.

## Order of work

1. Merge harness PR #22 (CI).
2. Owner approves the U2a run (and reviews the provisional design values).
3. U2a run through the harness (implementation, retry only if a real check fails, review), then the frozen acceptance run, then a draft PR on the Cogic repository.
4. Specify U2b with the owner after looking at the Before captures; implement, capture Before/After, owner design review.
5. Only after approval: merge, then U3 and U4.
