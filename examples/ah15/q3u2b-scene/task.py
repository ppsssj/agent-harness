"""Fixed definition of the second U2b call (AH-15): only webview-ui/src/webgl/scene.ts. Written before any model run. Nothing here calls an AI.

Everything else of U2b exists on the clone's work branch (commit 54232a9) and is verified: the pure module, CanvasPane.tsx and model.ts. The hidden pure acceptance (19) and the
hidden screen acceptance (17 checks) of AH-14 are reused unchanged. All texts and numbers that decide what the user sees are PROVISIONAL until the owner has seen the real screen.
"""

SCOPE = ["webview-ui/src/webgl/scene.ts"]
# Line ranges of scene.ts at commit 54232a9 (the file is unchanged by the AH-14 partial work). Everything the edits need is here; the model is told not to search.
CONTEXT_FILES = [
    "src/shared/jsxPropsEdgeLabel.ts",
    "webview-ui/src/webgl/model.ts#L654-L676",
    "webview-ui/src/webgl/styleProbe.ts#L10-L22",
    "webview-ui/src/webgl/scene.ts#L1-L70",
    "webview-ui/src/webgl/scene.ts#L118-L142",
    "webview-ui/src/webgl/scene.ts#L258-L345",
    "webview-ui/src/webgl/scene.ts#L484-L492",
    "webview-ui/src/webgl/scene.ts#L845-L880",
    "webview-ui/src/webgl/scene.ts#L1243-L1280",
    "webview-ui/src/webgl/scene.ts#L1300-L1312",
    "webview-ui/src/webgl/scene.ts#L1393-L1480",
    "webview-ui/src/webgl/scene.ts#L1828-L1850",
    "webview-ui/src/webgl/scene.ts#L2181-L2183",
]
CONTEXT_MAX_BYTES = 70000
CONTEXT_MAX_FILE_BYTES = 24000
CHECKS = ("lint", "lint-webview", "typecheck", "compile-q3", "unit-tests", "build-all")  # host-tests is optional (approved), no format check exists
TASK_ID = "ah15-q3u2b-scene"
MAX_AGENT_CALLS = 2  # one implementation call and one review; no retry
TOKEN_CAP_KNOWN = 200_000  # workflow total; the owner's 250,000 minus the room one response may overshoot a stopped call (about 50,000)
GROUP_SECONDS = 900

TASK_TEXT = """Task: finish the WebGL part of a feature in ONE file, webview-ui/src/webgl/scene.ts: draw the props label of a JSX relation edge. Everything else is already written and verified; do not change, re-read or re-create it: src/shared/jsxPropsEdgeLabel.ts (exports propsLabelVisible, nominalFontPx, type PropsEdgeLabel), webview-ui/src/webgl/model.ts (exports paintEdgeLabelRows and edgeLabelRowsSize, now at the end of the label painters), and CanvasPane.tsx (it already puts the key `jsxProps`, a PropsEdgeLabel, into the `data` of a single, non-aggregated, non-dataflow JSX relation edge). Change ONLY webview-ui/src/webgl/scene.ts. Follow its code style; add no dependency. The checks (eslint, tsc, the webview build) are run for you by ordinary programs; you cannot run them. Reply with one short line: what you changed.

HOW TO WORK (this decides the cost): every response you make is paid for with the whole context again, so the number of responses matters far more than their size. The Context Pack holds, with line numbers, every part of scene.ts you need; scene.ts has not been changed, so the line numbers are exact. Do NOT search and do NOT read other files or other parts of scene.ts. Make ALL your Edit calls in one response if you can (several Edit calls in a single response are allowed), at most two responses. The model.ts and module signatures you call are in the pack.

THE EDITS (all in scene.ts):
1. Imports (pack: lines 1-70). Add `import { nominalFontPx, propsLabelVisible, type PropsEdgeLabel } from "../../../src/shared/jsxPropsEdgeLabel";` and add edgeLabelRowsSize and paintEdgeLabelRows to the existing import list from "./model".
2. The label display type (lines 118-142): add an optional field propsLines?: string[].
3. The rule. Next to the field `densityLabels` (about line 863) add `private propsLabelsOn = false;` and a method syncPropsLabels() placed after syncGrowth() (lines 867-873). It computes `const on = propsLabelVisible({ layer: this.semanticLod, policyOn: this.densityLabels, exporting: this.exporting, zoom: this.vp.zoom, nominalPx: nominalFontPx(this.probe.edgeLabelStyle().text.font), targetPx: this.labelParams.scaleTargetPx });` and when `on !== this.propsLabelsOn` sets it, sets this.edgeRebuildPending = true and calls this.requestRender(). (This is the readability rule the Adaptive and density policies already use for card names. BadgeSlot.text is a TextStyle whose `font` is a CSS font string.) Call this.syncPropsLabels() immediately after every call of this.syncGrowth(): lines 490, 851, 878 and 1836 (applyViewport, zoom change).
4. In rebuildEdges: (a) the cast of `data` at line 1274: add `jsxProps?: PropsEdgeLabel` to the type; (b) line 1310, the condition that pushes the edge into this.labelEdges: add `|| data.jsxProps`; (c) after the existing `else if (data.label) { ... }` branch of the label block (pack lines 1393-1480; it ends with the placeReq.push of the plain label, before the closing braces that end the loop body) add `else if (data.jsxProps && this.propsLabelsOn) { ... }` that builds the props label the way the plain label branch does: `const slot = this.probe.edgeLabelStyle(); const lines = data.jsxProps.lines.map((l) => l.text); const size = edgeLabelRowsSize(lines, slot); const m = boxOverflow(slot.box) + 2;` then labelSpecs.push({ x: geo.labelX, y: geo.labelY, offsetY: 0, screenScale: false, w: size.w, h: size.h, margin: m, texKey: `props|${lines.join("\u00a6")}`, edgeId: e.id, propsLines: lines, paint: (ctx) => { ctx.translate(m, m); paintEdgeLabelRows(ctx, lines, slot); }, alpha: (data.muted ? 0.28 : 1) * fade }) and placeReq.push({ idx: labelSpecs.length - 1, key: route?.key ?? "", item: { id: e.id, cmds: geo.cmds, size: { w: size.w, h: size.h }, slot: data.labelSlot, priority: 0 } }) with the same field names and variables the plain label branch uses (read them in the pack: geo, route, fade, boxOverflow). The branch must not run for an edge that has data.aggregate or data.label (the existing branches come first).
5. debugLabels() (lines 2181-2183): add `propsLines: l.propsLines ?? null` to the object of every entry.
6. When propsLabelsOn is false nothing may differ from today: no extra label, no change to any route, node, existing label or its placement. Do not special-case layers or policies anywhere else: propsLabelVisible already limits the label to the Symbol layer under a readability policy, never while exporting.

Do not add tests."""
