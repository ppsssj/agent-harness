# AH-11 Q3 Props: specification and pre-run report

Status: **pre-registered, not run.** No AI call has been made for AH-11 and none is approved. Cogic frozen v0.3.0, the research material and the survey build are not touched.

## Goal

At the zoomed detail level the graph shows, for a JSX component relation, which props are passed (names, value as written, passing relation). The Inspector stays as it is. A value that static analysis cannot know is never shown. Requirement text: [AH_11_SURVEY_REQUIREMENTS.md](AH_11_SURVEY_REQUIREMENTS.md) Q3.

Fact: the analyzer already provides `GraphEdge.jsx.sites[].props` and the Inspector shows it (`JsxPropsList`). Only the graph renderers lack it. So no analyzer change, no `GraphPayload` change, and no `GraphEdge.sites[]` compression (not approved by the owner).

## Units

| Unit | Content | Needs |
| --- | --- | --- |
| U1 | Pure projection `src/shared/jsxPropsProjection.ts` (`formatPropValue`, `projectJsxProps`) | **first task**; hidden acceptance test |
| U2 | WebGL detail label uses the projection | U1; visual check |
| U3 | React Flow detail uses the projection | U1; visual check |
| U4 | Inspector `JsxPropsList` uses the same projection | U1; Inspector test |
| U5 | Visual check and frame time on the same machine | U2 to U4 |

Only U1 is specified for a run now. U2 to U5 get their own task text after U1 is accepted.

## U1 contract

The authoritative text is `TASK_TEXT` in `examples/ah11/q3u1/task.py` (frozen by hash, see below). Summary: names sorted by code unit order; per-name distinct values keyed by (kind, display) with site counts, more sites first; `receivedAs` from the first site in file/line/column order; spreads with unknown names make the projection incomplete and are never expanded; input order independence; input not mutated; plain data; prototype-like names handled as data.

## Write scope and Context Pack

- Write scope: new `src/shared/jsxPropsProjection.ts`; optionally one new test `src/test/jsxPropsProjection.test.ts`. Nothing else (no analyzer, no `GraphPayload`, no renderer, no existing test).
- Context Pack: `src/shared/protocol.ts` (JSX types), `src/webview/Inspector.tsx` (`JsxPropsList`), `src/analyzer/analyze.ts` lines 2880 to 2960 (where the sites are built).
- The reference implementation (`examples/ah11/q3u1/reference/`) and the acceptance test are never put in the pack or the clone.

## Acceptance

1. Hidden acceptance test: 15 tests, all pass (`examples/ah11/q3u1/run_acceptance.py`, runs outside the clone, checks the clone tree is unchanged).
2. Checks run by the harness: format, lint, typecheck, unit tests; the diff touches only the write scope.
3. Independent review of the diff (see below).

Validation of the test itself, done before this freeze: passes 15/15 on the reference implementation; 14 deliberate defects: 13 rejected, 1 equivalent (spreads merged ignoring names; kept as a known equivalent mutant, not counted as a gap).

## Pre-run report (for owner approval)

| Item | Value |
| --- | --- |
| Target | U1 only: one new module and its test |
| Expected AI calls | 1 implementation, at most 1 retry, 1 review: at most 3 |
| Token budget | AH-10 calls cost about 34,000 to 108,000 known tokens each; cap proposed: **170,000 known tokens** for the task, **600 s** per group; stop at the cap |
| Review needed | Yes: a new shared module read by two renderers and the Inspector |
| Verification time | `tsc --noEmit` about 5 s, root lint about 5 s, acceptance run under 1 minute; no VS Code host test for U1 |
| System load | Low (one Node process at a time, no browser) |
| Research impact | None: new file on the development branch only; v0.3.0, its VSIX and the survey build are untouched |
| Retry policy | The AH-10 controlled retry (frozen feedback of the failed checks only, no hidden test text) |

Numbers are estimates from AH-10 single runs, not guarantees. The 45.8 % (stored data: 45.9 %) cost drop seen in AH-10 is one observed comparison and is not used to plan this run.

## Freeze

`examples/ah11/q3u1/FREEZE.json` holds the SHA-256 of the task definition, the acceptance test, the acceptance runner, the reference, the Mocha parser (`tools/agent_harness/runner.py`) and the Cogic profile. `python examples/ah11/q3u1/freeze.py --check` verifies it. Any change after the pre-registration commit must be recorded as a deviation, not silently re-frozen.
