# AH-11 Survey-driven Requirements for Cogic (interim)

**Status of the evidence.** The figures below are the interim results of the running user study (25 valid respondents so far) **as supplied by the project owner in the AH-11 request**. They are not in any repository and were not recomputed here. The survey is not closed: nothing below is a final research result, and none of it changes the frozen v0.3.0, its VSIX, the survey build or the research data. Decisions are the owner's product decisions taken on interim evidence.

Notation: "preference" is the share of respondents preferring the existing (E) or the alternative (A) presentation; "ease" is the mean rating of ease of understanding (E / A).

Implementation status comes from a read-only reading of branch `feat/post-study-preparation` at `d49af85` (63 commits ahead of v0.3.0; the analysis payload and research paths are unchanged apart from the optional `GraphEdge.sites`). "Unverified" means the repository does not settle it.

## Q1. JSX Fragment

- **Evidence.** Preference E 48 %, A 24 %; ease E 4.28, A 3.72.
- **Problem.** The alternative (showing JSX structure) was understood less easily and preferred less; but some users may still want the inner structure.
- **Decision.** Keep the compact default graph; show the JSX inner structure only when the user chooses to expand it. Zoom alone never forces the expansion.
- **Rationale.** The existing presentation wins on both measures; expansion on demand serves the minority without charging everyone.
- **Acceptance criteria.** (1) The default graph and every zoom level without an explicit expand action are unchanged from the current output. (2) An explicit expand action on a node shows its JSX structure; collapsing restores the default exactly. (3) Zoom changes alone never expand or collapse. (4) The expanded structure comes only from analysis data; nothing is inferred.
- **Validation.** Projection unit tests for (1) to (3) and (4); a visual check in a real VS Code window; no performance regression against a baseline measured on the same machine.
- **Implementation status.** The analyzer reads Fragment only as the kind of a prop value (`jsx`); there is no Fragment structure in the payload: **a new analysis output is needed** (and re-verification, see below).

## Q2. Constructor

- **Evidence.** Preference E 12 %, A 68 %; ease E 3.76, A 4.24.
- **Problem.** The existing class presentation hides the constructor and the arguments passed to it.
- **Decision.** In the zoomed detail presentation show a Constructor card and the argument-passing relations; keep the compact class presentation when zoomed out.
- **Rationale.** Clear preference and better ease for the alternative; the detail layer is where extra information is expected.
- **Acceptance criteria.** (1) Zoomed out: no change. (2) Detail layer: each class with a constructor shows one Constructor card with its parameters. (3) Each `constructs` relation keeps its argument-passing relations and no relation is lost or duplicated. (4) Inspector and graph agree.
- **Validation.** Relation-set comparison with the current output (as COMP-S3 did); projection tests; visual check.
- **Implementation status.** `constructs` edges and constructor bodies are analysed; whether the payload carries a constructor node with parameters is **unverified**. Probably presentation plus a small projection; an analyzer change only if the parameters are missing.

## Q3. Props (first task)

- **Evidence.** Preference E 12 %, A 76 %; ease E 3.80, A 4.52.
- **Problem.** The graph does not show which props are passed; they are only in the Inspector.
- **Decision.** In the zoomed detail presentation show prop names, how each value is written, and the passing relation; keep the Inspector as it is; never show a value that static analysis cannot know.
- **Rationale.** Strongest preference and ease gain of the five questions.
- **Acceptance criteria.** (1) Zoomed out: unchanged. (2) Detail: for a JSX component relation, the props passed at its use sites with exact names and value text as written. (3) A spread of unknown content is flagged as unknown, never expanded into names. (4) An identifier or expression is shown as written, never resolved to a runtime value. (5) Inspector and graph show the same names and values. (6) Fixed layer and Alt/Ctrl zoom behaviour unchanged. (7) No relation lost or duplicated. (8) No frame-time regression measured on the same machine.
- **Validation.** See [AH_11_Q3_PROPS_SPEC.md](AH_11_Q3_PROPS_SPEC.md).
- **Implementation status.** **The analyzer already provides it** (`GraphEdge.jsx.sites[].props`: name, value kind, value text, delivered, receivedAs, spreads, children, propsParameter; analyzer unit tests exist); the Inspector shows it (`JsxPropsList`); the graph renderers (WebGL and React Flow) do not. A presentation-layer change is enough for the first units.

## Q4. Anonymous callbacks

- **Evidence.** Preference E 32 %, A 52 %; ease E 3.80, A 3.84.
- **Problem.** The alternative is preferred but not easier to understand; the difference in ease is negligible.
- **Decision.** Keep the existing graph presentation; give the callback and its call sites in the Inspector. **The Inspector approach is a design choice of the owner; the survey did not test it.**
- **Rationale.** A preference without an ease gain does not justify changing the default graph; the detail goes where users already look for details.
- **Acceptance criteria.** (1) Graph unchanged. (2) Inspector for a callback shows where it is defined and where it is invoked. (3) Containment in the source text and an actual call are shown as different things.
- **Validation.** Inspector projection tests; relation comparison; visual check.
- **Implementation status.** Callbacks are analysed (`analyze.ts` handles arrow and function expressions passed as arguments); how the Inspector presents them: **unverified**.

## Q5. Decorator

- **Evidence.** Preference E 44 %, A 32 %; ease E 4.12, A 4.20.
- **Problem.** No clear winner; decorators are invisible in the graph.
- **Decision.** Keep the default graph; in the detail presentation show a Decorator badge on classes and methods; the Inspector gives the definition, arguments, target and position; decorator application is kept apart from ordinary function calls.
- **Rationale.** Neither option dominates, so the less intrusive route (badge on demand, details in the Inspector) is chosen.
- **Acceptance criteria.** (1) Default graph unchanged. (2) Detail: badges on decorated classes and methods. (3) Inspector lists name, arguments, target and position. (4) A decorator application is not drawn or counted as a call.
- **Validation.** Projection and Inspector tests; relation comparison (no new `calls`); visual check.
- **Implementation status.** Decorators are read only by the NestJS adapter (`adapters/nest.ts`); a general decorator output is absent: **a new analysis output is needed**.

## Cross-cutting evidence

Among 125 responses on how information should be shown, 51 chose the detail step and 31 chose show-on-selection: 82 of 125 = 65.6 %. This supports progressive disclosure as a direction. It is not evidence for any particular Semantic Zoom algorithm.

## What is already built, and what is new

| Question | Data in the payload | Presentation | New analysis output needed |
| --- | --- | --- | --- |
| Q1 Fragment | no structure | no | yes |
| Q2 Constructor | edges yes, constructor card unverified | unverified | possibly |
| Q3 Props | yes (`jsx.sites`) | Inspector only | **no** |
| Q4 Callback | yes | Inspector detail unverified | no |
| Q5 Decorator | Nest only | no | yes |

Re-verification scope when the analyzer changes (Q1, Q5, possibly Q2): the relation sets against the frozen v0.3.0 analyser, the ACC-02 12/12 check, the COMP-S3 evaluation, cache cold/warm identity and the payload size. Q3 needs none of it as long as the analyzer and `GraphPayload` are untouched.
