# AH-13: the verified product state, reproduced (baseline for Q3)

## What went wrong in the first screenshots

The first Development Host (`examples/ah13/visual/evidence/`) showed a View menu `Auto | Folder | File | Symbol | Detail`. The owner remembered that Detail had been removed from that menu. Both are true; the cause is a **setting**, not a code difference.

| Question | Answer | Evidence |
| --- | --- | --- |
| Which policy ran in my first host? | `fixed`, the default (`cogic.experimental.semanticZoomPolicy` default `"fixed"`; my host used a fresh profile with no Cogic settings) | `package.json`, `src/shared/semanticZoom.ts` |
| Where is Detail hidden? | `webview-ui/src/App.tsx:2673`: `hidden: semanticPolicy === "adaptive" ? ["detail"] : undefined`. Under `adaptive` the menu has no Detail; under `fixed` and `density` it has | code read only; nothing was changed |
| What did the owner last verify? | policy `adaptive` with `cogic.experimental.adaptiveParams = {"fixedGeometry":"d2"}` (D2, Visibility-based Semantic Zoom), renderer `webgl`; default stays `fixed` and "D2 as default" is explicitly not decided (`docs/post-study/POST-STUDY-STATUS.md`, `BASELINE-FINAL.md`). Stored profile: `C:\dev\cogic-vscode-sandbox\user-data-d2\User\settings.json` | read only |
| Which build? | `C:\dev\Cogic` at `d49af85`, clean, `out/` and `media/webview` built 28 Dec 12:26 and 12:34 (just before that commit), VS Code 1.151.1 | read only |

## How the state was reproduced

The owner's own harness, unchanged: `e2e/b7-adaptive/layers.mjs` (identical to the copy in the sandbox): Playwright drives the installed VS Code with `--extensionDevelopmentPath=C:/dev/Cogic`, the demo workspace copied to the output folder, depth 3, window 1900x1000, Cogic panel maximised, Inspector open, `Fit Graph`. Outputs go only to `C:\dev\harness-runs\ah13-baseline\`; nothing was written to `C:\dev\Cogic` or the sandbox.

Result on the demo workspace (`baseline-adaptive-d2/`):
- `02-demo-adaptive-d2-view-no-Detail.png`: View = `Auto · Folder | Folder | File | Symbol`, **no Detail**. This is the verified state.
- `01-demo-fixed-policy-view-has-Detail.png`: the same run with `fixed`: View = `Auto · File | Folder | File | Symbol | Detail`. This is what my first host showed.
- The effective settings of both runs are in `settings-*.json`; `steps.json` of each run records `policy`.

## The baseline for Q3 (JSX fixture, verified configuration)

Same launch, same settings, the fixture workspace of `examples/ah13/visual/fixture-workspace` (root `App.tsx`, depth 2). Script: `examples/ah13/visual/baseline_capture.mjs` (the harness preamble unchanged, then a fixed zoom sequence).

| File | What it shows |
| --- | --- |
| `03-jsx-fixture-zoomed-out-fit.png` | Fit Graph, zoom 0.47, level Symbol: App, Badge, Button, Card, Toolbar cards and the JSX relations between them |
| `04-...zoom-step7.png`, `05-...zoomed-in-step14.png` | the same view after 7 and 14 identical wheel steps (zoom 0.70 and 1.03) |
| `06-...Card-focus-detail-and-inspector.png` | Card() clicked: the product's Focus Detail (card grows, shows its signature, `Focus 1 node Card` bar) and the Inspector beside the graph |
| `07-zoom-in-sequence.gif` | the 15 real zoom frames in a loop (a GIF made from real screenshots) |
| `baseline.json` | zoom and level of every frame, the settings, the window size |

## Honest limits of this baseline

- **No video recording.** Playwright's `recordVideo` makes the launch fail on this VS Code/Electron combination (`.monaco-workbench` never appears; reproduced twice; settings and arguments were ruled out by separate runs). The harness has the `NOVIDEO` switch for this; the GIF is made from real frames instead.
- **The Q3 target state is not in the baseline yet.** The baseline shows where props would appear (the zoomed Symbol and Focus Detail states) but contains no props, because the product has none there today. Alt/Ctrl zoom and layer pinning were **not exercised** here: NOT_RUN until a Before/After pair needs them.
- **Edge selection** by clicking the drawn route did not select the relation (the geometry coordinates and the page coordinates differ by a factor of about 1.08, not understood); the card was selected by its drawn position instead. The Inspector for the JSX *relation* (with its props list) is therefore still to be captured.
- The earlier tooling `win.ps1` (screen coordinates) is superseded by the owner's element-based harness for every further capture.

## What was not done

No product code was changed and no Detail button was removed or added. No Q3 renderer work was started.

## Update after the owner's approval (AH-13)

- **Approved baseline:** Adaptive + D2 + WebGL, on the existing development branch.
- **Edge click coordinates:** recorded as an open investigation item, not as a product defect. Observation: in the Playwright run the drawn Card card was at page position (585, 819) while `__cogicWebglDebug.geometry()` reported its centre at (541, 756), a factor of about 1.08 in both axes; a click at the geometry position hit empty space, and `hitAt` at that position still named the card. Not yet known: whether the geometry is in a different space (device pixels, a canvas offset), whether the page was scaled, or whether my reading of the geometry was wrong. To do: compare `devicePixelRatio`, the canvas `getBoundingClientRect`, and `hitAt` on a grid, with the product's own pointer tests (`e2e/prn-01a/pointer.mjs`) as the reference.
- **Fixture diagnostics (the red `3`):** the fixture had no `react` and `@types/react`, so `tsc` reported `react/jsx-runtime` missing and `JSX.IntrinsicElements` absent. It now has a `package.json` with pinned versions and a lock file (`node_modules` is not committed); `tsc --noEmit` reports 0 errors and the badge is gone in the real host with an identical graph layout. Use the fixture after `npm install --ignore-scripts` in a copy.
- **No more coordinate automation:** `win.ps1` is deleted. See profile 0.3.1-q3 and harness PR #24 (`input_device_control`).
