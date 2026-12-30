# RESUME (AH-14, waiting for the owner)

- Merged this turn: harness #24 (input_device_control), #23 (AH-13 prep), Cogic #119 (U2a) into the development branch only (`c6405eb`; main and v0.3.0 untouched).
- Open drafts: harness #25 (optional heavy checks are NOT_RUN when denied; 9 tests, 5 mutants; CI), and the AH-14 prep branch `feat/ah-14-q3u2b-prep` (stacked on #25).
- U2b was pre-registered (frozen, `docs/AH_14_Q3_U2B_PLAN.md`) and run once: FAILED, `STREAM_INPUT_TOKEN_CAP`, usage UNKNOWN (observed lower bound 295,285 input-side tokens, approved 250,000). **No further AI call is approved.** The partial work (module, CanvasPane, model.ts) passes all required checks and the 19 hidden pure tests; scene.ts is not started. `docs/AH_14_Q3_U2B_RESULTS.md`.
- No After screenshot, GIF or frame-time result exists. Before set: `examples/ah14/results-u2b/before-react-fixture/`.
- Rule: UI checks only through the Playwright harness (`examples/ah14/q3u2b/visual/`), resource guard `resource_guard.py`, no real mouse or keyboard.
