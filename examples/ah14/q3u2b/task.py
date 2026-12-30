"""Fixed definition of AH-14 Q3 unit 2b (JSX props on the relation edge, WebGL). Written before any model run. Nothing here calls an AI.

Every text, number and rule below that decides what the user sees (3 rows, 24 characters, the wording of the lines, the readability rule) is PROVISIONAL until the owner has
looked at the real screen.
"""

SCOPE = [
    "src/shared/jsxPropsEdgeLabel.ts",
    "src/test/jsxPropsEdgeLabel.test.ts",
    "webview-ui/src/components/CanvasPane.tsx",
    "webview-ui/src/webgl/scene.ts",
    "webview-ui/src/webgl/model.ts",
]
# Line ranges (path#Lfirst-Llast) of the development branch at c6405eb; the preflight refuses a range that cannot be read.
CONTEXT_FILES = [
    "src/shared/jsxPropsLabel.ts",
    "src/shared/jsxPropsProjection.ts",
    "src/shared/protocol.ts#L160-L215",
    "src/shared/semanticDensity.ts#L1-L60",
    "src/test/jsxPropsLabel.test.ts",
    "webview-ui/src/webgl/model.ts#L618-L662",
    "webview-ui/src/webgl/scene.ts#L118-L142",
    "webview-ui/src/webgl/scene.ts#L845-L880",
    "webview-ui/src/webgl/scene.ts#L1243-L1262",
    "webview-ui/src/webgl/scene.ts#L1305-L1312",
    "webview-ui/src/webgl/scene.ts#L1393-L1480",
    "webview-ui/src/webgl/scene.ts#L1828-L1850",
    "webview-ui/src/webgl/scene.ts#L2181-L2183",
    "webview-ui/src/components/CanvasPane.tsx#L1486-L1500",
    "webview-ui/src/components/CanvasPane.tsx#L1706-L1735",
    "webview-ui/src/components/CanvasPane.tsx#L4290-L4312",
]
CONTEXT_MAX_BYTES = 90000
CONTEXT_MAX_FILE_BYTES = 24000
CHECKS = ("lint", "lint-webview", "typecheck", "compile-q3", "unit-tests", "build-all")  # no format check: Cogic has no formatter; host-tests is optional (approved)
ACCEPTANCE_UNIT_TESTS = 19
ACCEPTANCE_UI_CHECKS = 17
ACCEPTANCE_FILE = "zzAcceptanceQ3U2b.test.ts"
TASK_ID = "ah14-q3u2b-props-on-edge"
RUN_PREFIX = "ah14q3u2b"
MAX_AGENT_CALLS = 3  # at most 2 implementation calls (one retry) and 1 review
TOKEN_CAP_KNOWN = 250_000
GROUP_SECONDS = 900

TASK_TEXT = """Task: show the props passed at the use sites of a JSX component on the JSX relation edge in the WebGL graph, at the Symbol layer, once the view is zoomed in far enough to read the text. Nothing else may change: not the analyzer, GraphPayload or any relation, not the layout or any route, not the card signatures, Focus Detail, the pinned layers of the View menu, Alt/Ctrl zoom, the Semantic Zoom policies, the existing badges and labels, the React Flow renderer or the Inspector. Follow the code style of the neighbouring files; add no dependency. Change only the files listed here.

Files: create src/shared/jsxPropsEdgeLabel.ts and src/test/jsxPropsEdgeLabel.test.ts (mocha tdd, like the other tests there); modify webview-ui/src/components/CanvasPane.tsx, webview-ui/src/webgl/scene.ts and webview-ui/src/webgl/model.ts. Nothing else. The checks (eslint for src and the webview, tsc, the unit tests, the full webview build) are run for you by ordinary programs; you cannot run them yourself. Reply with one short line: what you changed.

PART 1. The pure module src/shared/jsxPropsEdgeLabel.ts. It imports only types and functions from ./protocol, ./jsxPropsProjection and ./jsxPropsLabel (all exist; do not change them) and nothing from the DOM, React or Pixi. Export exactly:

- type PropsEdgeLabelLineKind = "sites" | "prop" | "more" | "spread"; interface PropsEdgeLabelLine { kind: PropsEdgeLabelLineKind; text: string }; interface PropsEdgeLabel { lines: PropsEdgeLabelLine[]; siteCount: number; hiddenProps: number; otherValues: number }.

- propsEdgeLabelFrom(sites: readonly JsxSite[] | null | undefined, limit?: number): PropsEdgeLabel | null. It returns null when sites is null, undefined or empty. Otherwise build label = propsLabelFrom(projectJsxProps(sites), limit) (pass limit through; undefined means the default of propsLabelFrom). If label has no rows, moreCount 0 and no unknownSpread, return null. Else the lines, in this order: (1) one line of kind "sites": the text "1 site" when label.siteCount is 1, otherwise "N sites"; (2) for every row of label.rows one line of kind "prop" whose text is row.text followed, only when row.variants > 0, by a marker " (+N value)" when N is 1 and " (+N values)" otherwise, N = row.variants; the marker is appended AFTER the row text and is never cut or shortened; (3) when label.moreCount > 0 one line of kind "more": "+N more prop" when N is 1, otherwise "+N more props", N = moreCount; (4) when label.unknownSpread one line of kind "spread" with the text "+ spread (unknown props)". Children are not drawn. siteCount = label.siteCount; hiddenProps = label.moreCount; otherValues = the sum of row.variants over the drawn rows. These three numbers are three different quantities (use sites; props that exist but are not drawn; other distinct values of the drawn props) and must never be mixed up. A prop that is passed with different values at different sites must never look like it has one value: its line always carries the marker. The input must not be changed (it may be frozen); the result is plain data and does not depend on the order of the sites.

- propsLabelVisible(input: { layer: string | null; policyOn: boolean; exporting: boolean; zoom: number; nominalPx: number; targetPx: number }): boolean. True only when policyOn is true, exporting is false, layer === "symbol", zoom, nominalPx and targetPx are all finite numbers greater than 0, and nominalPx * zoom >= targetPx. Otherwise false.

- nominalFontPx(font: string, fallback = 10): number. The size in px of a CSS font shorthand such as "600 10px Inter" or "italic 12.5px/1.2 'Foo Bar', sans-serif": the first number that is directly followed by "px", is preceded by the start of the string or whitespace and is followed by the end of the string, whitespace or "/". When there is none, or it is not greater than 0, return fallback.

PART 2. Give the scene the data (webview-ui/src/components/CanvasPane.tsx). toReactFlowEdges gets one new LAST optional parameter propsLabels?: ReadonlyMap<string, PropsEdgeLabel> (relation id to label). For a drawn edge that is not dataflow, is not aggregated (e.aggregated is false) and has exactly one member whose id is in the map, add the key jsxProps (the PropsEdgeLabel) to that edge's data; for every other edge add nothing (the data stays exactly as today). At the call site build the map with useMemo from the graph payload that is in scope there: for every edge of graph.edges with edge.jsx?.sites?.length, propsEdgeLabelFrom(edge.jsx.sites), skip null, key = edge.id; pass it as the new last argument and list it in the dependencies. React Flow ignores the unknown data key.

PART 3. Draw it (webview-ui/src/webgl/model.ts and scene.ts).
- model.ts: next to paintEdgeLabelLines add paintEdgeLabelRows(ctx, lines: readonly string[], slot, borderColor?) and edgeLabelRowsSize(lines, slot): the same box style as the two-line label, with one text row per line and the width of the widest row. Do not change the behaviour of the existing functions.
- scene.ts, the rule: a private boolean propsLabelsOn, computed by propsLabelVisible({ layer: this.semanticLod, policyOn: this.densityLabels, exporting: this.exporting, zoom: this.vp.zoom, nominalPx: nominalFontPx(this.probe.edgeLabelStyle().text.font), targetPx: this.labelParams.scaleTargetPx }). This is the readability rule the Adaptive and density policies already use for card names (the on-screen size a text must reach). A method syncPropsLabels() recomputes it and, when the value changed, sets edgeRebuildPending to true and requests a render, as syncGrowth() does for the card growth. Call it wherever syncGrowth() is called (zoom change in applyViewport, the semantic layer change, setDensityLabels).
- scene.ts, the label: in the edge label loop, for an edge with data.jsxProps, without data.aggregate and without data.label, while propsLabelsOn is true, push a label spec made from data.jsxProps.lines.map((l) => l.text) with the new row painter and size, and a placeReq like the one of the plain single label (same route key and slot, priority 0, below every badge), so that the existing placement and obstacle avoidance place it. Labels are world-space like the other edge labels (screenScale false). The texKey must contain every line. Give the label display an optional propsLines?: string[] and set it. Edges with data.jsxProps must also go into this.labelEdges (the line with data.aggregate || data.label), so that label-only refreshes see them.
- scene.ts, diagnostics: debugLabels() adds propsLines: l.propsLines ?? null to every entry.
- When propsLabelsOn is false nothing may differ from today: no extra label, no change to any route, node, existing label or its placement. Never draw this label at the Folder, File or Detail layer, under the fixed policy or while exporting (the rule above already says so; do not special-case it elsewhere).

Do not add tests for the scene; add unit tests for PART 1 in src/test/jsxPropsEdgeLabel.test.ts."""
