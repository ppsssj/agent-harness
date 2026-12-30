# RESUME (AH-13, waiting for the owner)

- AH-12 is closed: harness PR #21 merged, Cogic PR #118 (U1) merged into `feat/post-study-preparation` (`77d64a6`). The AH-12 run stays FAILED in the record; an erratum was added (the graphMerge.ts context file was never in the pack).
- Harness fix: PR #22 (preflight, control characters, no retry for unstartable checks). Merge it before any new real run.
- Q3 U2a prepared and frozen (`examples/ah13/q3u2a/`, `docs/AH_13_Q3_U2_PLAN.md`, `profiles/cogic/profile.v0.3.0-q3.json`): **no AI call made, none approved for U2a yet.**
- Baseline screens: the first host ran policy `fixed` (default). The verified state is `adaptive` + D2 (Detail hidden by design). Reproduced with the owner's harness: `docs/AH_13_BASELINE_STATE.md`, images in `examples/ah13/visual/baseline-adaptive-d2/`. Use `baseline_capture.mjs`, not `win.ps1`.
- Scratch: `C:\dev\harness-runs\` (`cogic-ah13-q3u2a` agent clone, `cogic-ah13-ref` has the reference implementation: never show it to an agent; `ah13-q3` run directory with the approved profile copy and spec).
