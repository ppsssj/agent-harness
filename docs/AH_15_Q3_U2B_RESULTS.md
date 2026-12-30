# AH-15: Q3 U2b finished: JSX props on the relation edge (WebGL), with real-screen evidence

Product: Cogic **draft PR #120** (4 files, +152 lines, base `feat/post-study-preparation` `c6405eb`). **Not merged: it waits for the owner's review of the real screen.** Evidence: `examples/ah15/results/` (images in `screens/`, data in `data/`, run record in `workflow-state/` and `workflow-evidence/`). Product result and harness result are kept apart below.

## 1. Harness result

| Item | Value |
| --- | --- |
| Controller verdict | **COMPLETED**, verifier `VERIFIED`, 2 calls, 0 retries |
| Required checks (attempt 1) | eslint, webview eslint, `tsc`, compile, mocha, `build:all`: all PASS |
| Optional heavy check | `host-tests` (the real VS Code suite): approved (resource guard passed), **PASS, 674 passing** |
| Independent review | `NO_BLOCKING_FINDINGS` (diff matches the specification point by point; one non-blocking note: a change of `exporting` does not itself call the rule) |
| Known tokens (confirmed, none UNKNOWN) | **85,827**: implementation 72,461 (3 responses, 14 tool calls: Edit 13, Read 1; 40 s), review 13,366 |
| Split of the total | fresh input 8, cache read 50,410, cache write 29,468, output 5,941 |
| Cost (host estimate, not billing) | 0.1823 USD (0.1342 + 0.0481) |
| Budget | owner's 250,000 total; workflow total 200,000 (so that the cap plus one overshooting response stays inside 250,000); **no cap was reached, no overshoot** |
| Manual steps | approval of the real call (1), approval of the optional host suite (1, after the resource guard), then every verification below |

Against the first call: 295,285+ unconfirmed input-side tokens, 8 responses, 23 tool calls, stopped. The prompt told the model to make all edits in few responses and not to search, and the pack held every needed range with line numbers; 3 responses were enough. This is **one observation**; it is not claimed as a general saving.

## 2. Product result (Adaptive + D2 + WebGL, valid React fixture, real VS Code host, Playwright harness)

| Check | Result | Evidence |
| --- | --- | --- |
| Hidden pure acceptance (19) | 19 of 19 (earlier run on the same module) | `examples/ah14/results-u2b/partial-acceptance.json` |
| **Independent screen acceptance (17 checks)** | **17 of 17**, no change to the check script | `data/ui-acceptance-after.json` |
| Props hidden when zoomed out (Fit, zoom 0.47) and below the readable size (zoom 1.03) | yes: 0 labels | `data/states-after-log.json`, `screens/01`, `02` |
| Props drawn when zoomed in | from zoom 1.15 (text 10 px × 1.15 ≥ the policy target 11 px), 5 labels, staying to zoom 2.2 | `screens/03`, `04`, `05`, `16-*.gif` |
| Folder and File layers | never, at any zoom (pinned and in the sweeps) | acceptance F, `screens/11`, `12` |
| `fixed` policy | never (product default unchanged) | acceptance H |
| Several use sites with different values | Card (2 sites): `count=2 (+1 value)`, `title="Details" (+1 value)`; the marker is never cut | `screens/06` |
| Many props | Card has 5: three rows and `+2 more props` | `screens/06` |
| Spread of unknown content | Button: `+ spread (unknown props)` | `screens/07` |
| Three quantities kept apart | use sites (`2 sites`), other values (`(+1 value)`), props not shown (`+2 more props`) | the label model; hidden test |
| Cut-off and overlap | text not cut in any capture; label boxes sit on top of edge lines as the existing labels do; no label-label overlap seen in the fixture. Dense graphs not tested | `screens/04`, `06`, `07`, `08` |
| Existing layout | **nodes and routes identical Before/After at all 19 steps; other labels identical** (also where props labels are drawn) | `data/fp-compare.json` |
| Focus Detail | same Before and After (card grows, signature, `Focus 1 node` bar, Inspector); the props label is also drawn during a Focus when zoomed enough | `screens/15`, `14` |
| Alt zoom, Ctrl + wheel, pinned layers | same layer and same zoom Before and After in every capture; Alt at a pinned File layer shows nothing (acceptance G) | `data/states-*-log.json`, `screens/09`, `10`, `11`, `12`, `13` |
| Inspector | unchanged; **graph and Inspector agree** for the three relations of `App` (site counts, shown values, other-value markers, hidden-prop counts) | `data/parity.json`, `screens/14` |
| Frame time (5 + 5 alternating runs) | within the limits recorded before measuring: rAF median 16.7 → 16.7 ms, p95 16.8 → 16.8 ms (+0 %), no frame over 50 ms, no long task. **Caveat:** this PC is held at 16.7 ms by the 60 Hz sync, so that figure cannot show a small cost. The scene's own figures did rise: frame work median 0.60 → 0.74 ms (+23 % of a small number), maximum 2.1 → 2.7 ms, edge-rebuild maximum 1.3 → 1.8 ms, draw calls 9 → 10 | `data/frames2-report.json` |

## 3. Classification of failures along the way (product, tool, environment)

All 17 screen checks passed the first time: no product defect and no check-tool defect was found by them. Defects found in my **evidence tools** while capturing (all fixed in the tool, none touched the product): a bash quoting error that overwrote the frame-time result files; two frame-time loops that overlapped (their results were discarded and the measurement was repeated with one loop and a guard that waits instead of running); wrong click positions for `App()` and `Card()` (taken from a state that is not Fit), so the first Inspector and Focus captures showed nothing selected; an Inspector tab selector that did not match; and a first Windows-path-free comparer that compared ids containing the run folder (the fingerprint comparison was made path-independent and shown to be stable: two runs of the same build, 0 differences).

## 4. What is not done or not verified

- **Export** (JPG, HTML report): not tested. The reviewer noted that `exporting` is an input of the rule but a change of it does not trigger the rule; the label could follow the on-screen state into an export.
- **No unit-test file for the new module in the repository** (the first call, which was to write it, was stopped; the second was limited to `scene.ts`). The hidden suite that verifies it (19 tests, validated against 25 defects) is not in the Cogic repository; adding it as the repository's test needs the owner's consent.
- Inspector comparison covers the three relations of `App`; the two of `Toolbar` were not compared. Aggregated edges (several relations on one drawn edge) get no label by design. Dense graphs (hundreds of edges), more than 3 props at many sites, React Flow, and Ctrl + wheel on macOS were not tested.
- The design (3 rows, 24 characters, wording, colours, spacing, first-visible zoom 1.15, label position on the route) is **provisional**. The owner has not yet looked at it.

## 5. For the owner's review

Open `screens/04` (zoomed in, Before | After), `06` (Card, Button and Badge labels close up) and `16-zoom-in-sequence-after.gif`. Decisions asked: the wording and order of the lines, whether a label should appear at 1.15 or later or only in the Focus, the position and look of the box, the row count (3), and whether the module's test file should be added from the hidden suite.
