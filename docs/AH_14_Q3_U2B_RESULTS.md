# AH-14 Q3 U2b: first run, stopped by the budget guard (no visual result yet)

Raw data and the partial work: `examples/ah14/results-u2b/`. **No screen change exists yet: there is no After screenshot, no GIF of the feature, no frame-time comparison.** Everything below is stated as observed; the product result and the harness result are kept apart.

## 1. Harness result

| Item | Value |
| --- | --- |
| Controller verdict | **FAILED**, reason `STREAM_INPUT_TOKEN_CAP` (the guard stopped the running implementation call) |
| AI calls | 1 of 3 (the implementation call). No retry and no review were made |
| Known tokens | **UNKNOWN.** A call that is stopped never reports its final usage. The stream shows a lower bound: **295,285 input-side tokens over 8 completed model responses** (the whole context is counted again at every response). The approved total was 250,000, so the budget was exceeded by that one call |
| Output tokens, cost estimate | unknown (not reported); the cost field of the ledger is 0 because nothing was reported, not because nothing was spent |
| Time | 198 s for the call; the controller returned before any check ran |
| Prompt, pack | prompt 41,230 bytes, Context Pack 34,085 bytes of line ranges (preflight: no finding) |
| Tool use | 23 tool calls: Edit 9, Grep 7, Read 6, Write 1 |
| Owner rule applied | "usage UNKNOWN or budget exceeded: stop further calls" (AH-14 request). **No further AI call was made** |
| Manual steps | approval of the real call (1); deterministic re-check and acceptance run of the partial state (read-only); evidence copied |

What the guard did: with `enforceStreamInput` the call is stopped as soon as the input side of the completed responses reaches what is left of the total budget. It did its job (the budget is not exceeded further), and the work already written to disk was kept. What it cannot do is stop a call before the first response, nor tell the owner beforehand that one call would be this large.

## 2. My sizing was wrong

I proposed 250,000 tokens for two implementation calls and a review, from two single observations (73,187 for U1, 53,183 for U2a: small pure modules). U2b reads and changes three large files and had to look around beyond its pack (7 Grep, 6 Read); the context per response grew from 23,786 to 47,228 tokens, and eight responses already summed to over 295,000 input-side tokens, cache reads included. The number was an estimate from the wrong kind of task, and the approval was built on it. Lesson recorded: for renderer units a single call can cost several times a pure-module call, and the budget should be set per step (`stepMaxTokens`) as well as in total.

## 3. Product state (deterministic checks, no AI, partial work kept in the clone)

| Part of the task | Status | Evidence |
| --- | --- | --- |
| Part 1 `src/shared/jsxPropsEdgeLabel.ts` (69 lines) | written | hidden pure acceptance **19 of 19** |
| Part 2 `CanvasPane.tsx` (+20 lines): label map, `data.jsxProps` | written | builds |
| Part 3 `model.ts` (+19 lines): `paintEdgeLabelRows`, `edgeLabelRowsSize` | written | builds |
| Part 3 `scene.ts`: the rule flag, the label spec, `propsLines` | **not started** | `git status`: scene.ts untouched |
| Required checks on this partial tree (profile 0.4.0-q3b) | lint, webview lint, `tsc`, compile, mocha, `build:all`: **all PASS**, evidence `VERIFIED`; `host-tests` NOT_RUN (no approval at that point) | `partial-state-checks/` |
| Independent UI acceptance (17 checks) | not run on this tree: nothing is drawn yet | |

This is not a completed unit: the visible feature does not exist, and nothing was merged or put in a PR in Cogic. The partial work is kept in the scratch clone `C:\dev\harness-runs\cogic-ah14-q3u2b` and as `partial-work-*` files here.

## 4. What is ready for the next attempt

- Frozen pre-registration (`28dd5b2`): task, hidden tests (19 pure, 17 screen), reference and 25-defect validation (all rejected), profile 0.4.0-q3b, Playwright acceptance, regression and frame tools, resource guard. The screen acceptance on the unmodified product gives 7 passed and 10 failed, as it must. The geometry fingerprint is deterministic (two runs of the same build: 0 differences in 19 steps).
- Before set with the valid React fixture (`before-react-fixture/`): zoomed out (0.47), 0.83, 1.15, zoomed in (1.44, 2.20) and a GIF of the 15 zoom steps. In them the JSX relations are plain lines at every zoom: there is nothing where the props will appear. The red diagnostic badge of the first fixture is gone.
- Not measured yet (needs the After build): frame time (limits recorded: median +10 %, p95 +15 %, no new frame over 50 ms), overlap, cut-off, Focus Detail, layer pinning, Alt/Ctrl zoom with the feature present, Inspector parity.

## 5. Options for the owner (no AI call is made until one is chosen)

A. **Continue from the partial work.** A second run whose only job is `scene.ts` (Part 3): the new module, `CanvasPane.tsx` and `model.ts` are already done and verified, so the task text would name them as existing. A smaller pack (the scene ranges only) should cut the exploration. Proposed budget: 450,000 known tokens for at most 2 implementation calls and 1 review, plus a per-step cap so that one call cannot take everything, 900 s. This is an estimate with the same weakness as the last one; the first call may again need more.
B. **Stop here** and keep the pre-registered materials.
C. Change the design first (for example, only the readability rule and the data path now, and the drawing in a later unit).

## 6. Harness issue found (separate from the product)

A call that the stream guard stops reports `UNKNOWN` usage even though the stream showed 295,285 input-side tokens; the controller blocks the next call because of the unknown, which is the intended safe behaviour, but it also means the owner pays an unknown amount for a half-finished result. Possible improvements (not made): a per-call warning before the first response when the pack and the estimated context are large; a `stepMaxTokens` default; reporting the observed lower bound in the ledger summary line. To be decided separately from any Cogic change.
