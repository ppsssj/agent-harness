# AH-14 Q3 U2b: JSX props on the relation edge (WebGL): plan, acceptance freeze, pre-run report

Status when this was frozen: **prepared, not run.** Cogic dev branch `feat/post-study-preparation` at `c6405eb` (U1 and U2a merged). Frozen v0.3.0, `main`, product defaults and research material are not touched. Harness PRs #22 to #24 are merged; this work stands on PR #25 (optional heavy checks, not yet merged).

## Owner decisions (from the AH-14 request)

Configuration Adaptive + D2 + WebGL. No props at the Folder and File layers. At the Symbol layer the existing Adaptive readability rule decides when the text is large enough. No new global Detail layer. Focus Detail, pinned layers and Alt/Ctrl zoom are kept. Props go on the JSX relation edge, through the existing label placement and obstacle avoidance. Several use sites are never shown as one value; **three different numbers are kept apart: use sites, other distinct values, props that exist but are not drawn.** First count 3, provisional. The Inspector keeps showing every use site and value. No analyzer, `GraphPayload` or relation change.

## What the unit does (provisional wording and numbers)

| Part | Content |
| --- | --- |
| Pure `src/shared/jsxPropsEdgeLabel.ts` | `propsEdgeLabelFrom(sites)` builds the lines: `N sites`; one `name=value` row per drawn prop with ` (+N values)` after it when the prop has other values (never cut); `+N more props`; `+ spread (unknown props)`. `propsLabelVisible(...)`: Symbol layer, a readability policy, not exporting, and `nominalPx × zoom ≥ targetPx`. `nominalFontPx(font)` reads the label font size. Built on U1 (`projectJsxProps`) and U2a (`propsLabelFrom`) |
| `CanvasPane.tsx` | passes the label of every single-relation JSX edge to the scene as `data.jsxProps` (a map built from `graph.edges`); aggregated edges get none; React Flow ignores the key |
| `webgl/model.ts`, `scene.ts` | `paintEdgeLabelRows`, a rule flag `propsLabelsOn` (re-evaluated on zoom, layer and policy changes like the card growth), one more label spec per JSX edge placed by the existing `placeLabels`, a read-only diagnostic `propsLines` in `debugLabels()` |

Readability rule reused: the policy's `scaleTargetPx` (11 px for Adaptive, 7 for density), which is what decides when a card name is large enough. With the edge label font of about 10 px the labels appear at about zoom 1.1; the owner reviews that on screen. Under the `fixed` policy nothing changes.

## Acceptance, frozen before the run (neither is shown to the implementer)

1. **Pure part**, `examples/ah14/q3u2b/acceptance.test.ts`: 19 tests. Reference implementation 19 of 19; **25 deliberate defects, all rejected** (log in `validation-result.json`).
2. **Screen part**, `visual/acceptance_ui.mjs`, 17 checks in the real VS Code host through the owner's Playwright harness: hidden when zoomed out (Fit, zoom 0.47); the five JSX edges of the React fixture get a label when zoomed in, first appearing between zoom 0.6 and 2.2, staying while zooming in, gone after zooming out; the **exact lines** for each of the five relations (Card with two uses and different values, Button with a spread, two single-use Badges, Toolbar); non-JSX relations carry no props label; the labels are not covered or hidden by the existing declutter; Folder and File layers never show them at any zoom; Alt + wheel at a pinned File layer zooms without changing the layer and shows nothing; `fixed` policy shows nothing at any zoom. Run on the unmodified product (`c6405eb`) it gives 7 passed (the hide and unchanged checks) and 10 failed (the show checks), as it must. **The positive path was not validated against a reference wiring** (there is none); a failing positive check after the run is examined first as a possible defect of the check itself, and any change is recorded as a deviation.
3. **No regression of the existing screen**, `fingerprint.mjs` and `compare_fingerprints.py`: nodes and routes identical Before and After at every step (Auto Fit and 12 zoom steps, Folder, File and Symbol layers); other labels identical wherever no props label is drawn; where one is drawn, label changes are listed, not failed.
4. **Frame time**, `frames.mjs`: the same zoom and pan script in the range where the labels are drawn, 5 runs Before and 5 After, alternating, on this PC only. Limits recorded before measuring (from `AH_13_Q3_U2_PLAN.md`): median After ≤ Before + 10 %, p95 ≤ Before + 15 %, no new frame over 50 ms. A result outside is reported as a regression.
5. **Checks run by the controller** (profile 0.4.0-q3b): eslint, webview eslint, `tsc --noEmit`, project compile, mocha on `jsxProps*` tests, `build:all` (the webview build, which the root `tsc` does not cover). `host-tests` (the real VS Code suite) is optional and heavy; it is approved for this run and, if it fails, is reported, not hidden.
6. Real screen evidence (Before/After, zoomed out and in, several sites with different values, many props, Focus Detail, layer pinning, Alt/Ctrl zoom, Inspector beside the graph, a GIF, overlap and cut-off) is taken after the run with the Playwright harness. No real mouse or keyboard is used.

## Resource guard (Windows, this PC)

The Peephole guard values are Linux-specific (PSI). The counterpart used here (`visual/resource_guard.py`): at least 3,000 MB free memory, CPU at most 70 %, no other VS Code process; one Electron host at a time; no run while the mutation or test suites run. Checked before every host start.

## Pre-run report

| Item | Value |
| --- | --- |
| Target | the pure module and its test, plus wiring in `CanvasPane.tsx`, `scene.ts`, `model.ts` |
| AI calls | at most 2 implementation (one retry only if a check fails), 1 review: at most 3 |
| Known tokens | 250,000 (cache reads included); enforced between calls, the stream cap acts on the input side of a running call only |
| Time | 900 s for the controller part; host timeout 420 s per call |
| Context Pack | 34,085 bytes, line ranges: the U1 and U2a modules, the JSX types, the readability parameters, the label code of the scene (about 160 lines) and the edge builder (about 70 lines) |
| Auth | Claude Code subscription only; no Codex; no paid API |
| Review | required (shared module plus renderer code) |
| Verification time | checks about 2 minutes per attempt including `build:all` and the host suite |
| Research impact | none: work branch of the development branch, nothing merged before the owner approves the screen |

## Known risks

A multi-row label per JSX edge costs a texture each; label placement in a dense graph may overlap; the aggregated-edge case (several relations on one drawn edge) shows no label by design; `scene.ts` and `CanvasPane.tsx` are large and only line ranges are read.
