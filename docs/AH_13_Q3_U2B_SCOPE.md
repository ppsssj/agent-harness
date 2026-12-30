# AH-13 Q3 U2b: scope report (nothing is implemented, no AI call is approved for it)

Decisions already taken by the owner: configuration is Adaptive + D2 + WebGL, on the existing development branch; product defaults and frozen versions are not changed; Q3 props are designed around the **existing JSX relation edges**; card signatures and Focus Detail stay; props passed with different values at different use sites are **never merged into one value**; count, colour, character limit and placement stay provisional until the owner has seen the real screen; the final visual check uses a valid React fixture.

## What the code shows (read only; items marked UNVERIFIED are for the first step of U2b)

- A JSX relation is a `calls` edge whose id ends `@@jsx@@`; one edge stands for all use sites of that component and carries `GraphEdge.jsx.sites[]`. U1 and U2a turn those sites into rows (`projectJsxProps`, `propsLabelFrom`).
- The WebGL scene draws edge text in `webview-ui/src/webgl/scene.ts` (`paintEdgeLabel`, `paintEdgeLabelLines`, `labelSpecs`) and places it with `placeLabels` in `src/shared/edgeLabel.ts` (position on the route, obstacle avoidance, leader lines, a two-line form). The flow edges are built in `webview-ui/src/components/CanvasPane.tsx` (the block that builds `labelSlot`, `data.label`, `members`). **Today no JSX data reaches the scene** (no `jsx` in `webgl/*.ts`, `App.tsx` or `CanvasPane.tsx`); only the Inspector reads it.
- UNVERIFIED: whether each flow edge's `members` still carry `jsx.sites` at the point where `data` is built, and how an edge that aggregates several relations (`aggregate:` ids) should show props.
- The Inspector's `JsxPropsList` (`Inspector.tsx:287`) lists, per use site, name, written value, delivery and `receivedAs`; it already keeps sites apart.

## Proposed U2b (one unit, WebGL only)

1. **Data:** carry the label rows (from `propsLabelFrom(projectJsxProps(sites))`, computed once per edge, not per frame) into the flow edge data in `CanvasPane.tsx`. No change to the analyzer, `GraphPayload` or `GraphEdge`.
2. **Drawing:** in `scene.ts`, at the Symbol layer under Adaptive D2, for a JSX relation edge only, add a multi-row label next to the relation (the existing label machinery: a new label spec that is placed by `placeLabels` with the same obstacle rules). Zoomed out, and at every layer other than Symbol, nothing changes: no new label.
3. **Values that differ between sites:** a row whose prop has `variants > 0` shows a visible marker with that number next to the shown value (for example `title="Overview" +1`; the form is provisional), and the Inspector's per-site list stays the place to see each one. A label never shows one value for a prop that has others. The hidden test of U2b checks this.
4. **Unknown content:** `unknownSpread` is drawn as a marker (a trailing `…` or `{...}`, provisional), never expanded into names; `moreText` is drawn as given.
5. **Provisional:** 3 rows, 24 characters, wording, colour, spacing, opacity. All constants in one place.
6. **Not touched:** card signatures, Focus Detail, layer pinning, Alt/Ctrl zoom, the Semantic Zoom policies, existing badges and labels, React Flow (a later unit), the Inspector (a later unit, parity only if needed).

Files expected to change: `webview-ui/src/components/CanvasPane.tsx`, `webview-ui/src/webgl/scene.ts`, possibly `webview-ui/src/webgl/model.ts`, and one small new shared helper for the label box size if needed; plus tests. Not expected: `src/analyzer/**`, `src/shared/protocol.ts`, `Inspector.tsx`.

## How U2b would be verified (all on the owner's Playwright harness; no real mouse or keyboard)

- Pure part: a hidden acceptance test for the new helper (label box size, `variants` marker text), written and frozen before the AI run, validated against deliberate defects as in U1 and U2a.
- Existing suites: eslint, webview eslint, `tsc`, the unit tests, and the real VS Code host suite (its own approval, run separately).
- Screen: Before/After with the same code, the same fixture (valid React, zero diagnostics), the same zoom and window; zoomed-out and zoomed-in; the Inspector beside the graph for the same relation; a GIF from real frames; label overlap, cut-off text and edge readability; layer pinning and Alt/Ctrl zoom unchanged. Frame time on this PC against the limits recorded in `AH_13_Q3_U2_PLAN.md` (median +10 %, p95 +15 %, no new frame over 50 ms).
- A visual change is not merged before the owner has reviewed the real screen.

## Cost and risk (estimates, not guarantees)

Larger than U1 and U2a: it reads `scene.ts` and `CanvasPane.tsx` (each far above the context pack's per-file limit, so the pack uses line ranges). Proposed: 2 implementation calls at most (one retry), 1 review, 250,000 known tokens, 900 s. The review is required. Risk: label placement in dense graphs (overlap), the cost of a multi-row texture per label on the frame time, and the aggregated-edge case.

## Questions for the owner before U2b is specified

1. At which zoom may the props label appear (any Symbol layer, or only above a zoom value; the Adaptive readability rules give a natural answer)?
2. A relation with several use sites: one label for the whole edge (the projection's merged rows with `+N` markers), or none until the edge is selected or in the Focus?
3. Is the `+1` marker for differing values the right idea, or would you prefer a count of sites (`2 sites`)?
