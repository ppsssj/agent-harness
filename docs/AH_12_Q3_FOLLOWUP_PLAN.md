# AH-12 Q3 follow-up plan: units U2 to U5 (plan only)

No AI call is made or approved for any unit below. Every unit needs its own pre-run report and an owner approval. Preconditions for all: the U1 draft PR (Cogic #118) is reviewed and merged into `feat/post-study-preparation` by the owner; the runner defect (backslashes in argv) is fixed or every profile uses forward slashes; the Cogic profile is approved by the owner.

## Order and scope

| Order | Unit | Write scope | Reads | Why in this order |
| --- | --- | --- | --- | --- |
| 1 | **U4 Inspector uses the projection** | `webview-ui/src/components/Inspector.tsx` (`JsxPropsList` only), its test | `src/shared/jsxPropsProjection.ts`, `protocol.ts` | Smallest consumer; the Inspector already shows these data, so the visible result must stay equal in content: a regression check on U1 in real use |
| 2 | **U3 React Flow detail label** | the React Flow edge/card component and one new small presentation helper, tests | U1 module, the semantic-zoom detail threshold code | Plain DOM, easiest to check visually |
| 3 | **U2 WebGL detail label** | the canvas label drawing code, tests | U1 module, `edgeLabel.ts`, `centerLabel.ts` | The costliest path (text on a canvas, frame time); do it after U3 settles the wording |
| 4 | **U5 visual and frame-time check** | no product code; evidence only | the three above | Measures on one machine, before and after |

Never in scope for U2 to U5: the analyzer, `GraphPayload`, `GraphEdge.sites[]` compression (not approved), the zoomed-out presentation (it must stay unchanged), anything under research or protected paths, the frozen v0.3.0 or the survey build.

## Per-unit acceptance (draft)

- **U4:** the Inspector lists the same prop names, value texts, spread flags and children counts as before for the existing analyzer fixtures; a hidden test compares old and new output on a set of sites; the component test passes.
- **U3 and U2:** zoomed out: byte-identical presentation; detail level: for a JSX component relation the label shows names and values exactly as `projectJsxProps` gives them (the `display` strings), an unknown spread shown as unknown, the same text in both renderers; a long list is cut with an explicit "+N more" marker, never silently.
- **U5:** a real VS Code window check (not only unit tests) on the sample workspace, screenshots kept, frame time before and after on the same machine with the same method as the baseline in `docs/post-study`, no regression beyond the agreed margin (to be set by the owner before the run).

## Verification plan

Per unit: eslint, `tsc --noEmit`, webview lint (`npm --prefix webview-ui run lint`), the unit tests for the touched module, a hidden acceptance test written and validated against a reference implementation with deliberate defects before any model call (as in U1), the independent read-only review, the Git diff proving that the analyzer and `GraphPayload` are untouched. The VS Code host suite (`npm test`, heavy: downloads and starts a VS Code instance) runs once per renderer unit and needs the recorded `heavy_host_test` approval; whether it prints a Mocha summary the parser can read is still unverified and must be checked on a plain host run first.

## Budget proposal (to be confirmed per unit)

Based on one U1 call (73,187 known tokens), not a guarantee: renderer units read more files, so propose 250,000 known tokens and 3 calls per unit, 900 s. The review is required for each. The retry uses the excerpt pack only when a check prints locations; otherwise it falls back to the full pack (observed in AH-12).

## Open questions for the owner

1. The "+N more" limit and the wording of the label.
2. The frame-time margin for U5.
3. Whether the Inspector (U4) should change at all, since the survey did not ask for it.
