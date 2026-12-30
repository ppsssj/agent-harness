# RESUME (AH-13, waiting for the owner)

- Merged: harness #21 (AH-12 record), #22 (preflight, control characters, no retry for unstartable checks); Cogic #118 (U1).
- Open drafts: harness #23 (this branch: Cogic profile 0.3.1-q3, U2a freeze and results, U2b scope, visual tooling), harness #24 (`input_device_control` approval action; #23's profile 0.3.1 needs it); Cogic #119 (U2a, new files only, not merged).
- U2a ran once: 2 of 3 calls, 65,962 of 170,000 tokens; acceptance 15/15; review without blocking findings; the controller verdict is FAILED (a heavy check in my profile raised a gate that was denied). `docs/AH_13_Q3_U2A_RESULTS.md`.
- Rule: Cogic UI checks use the Playwright Electron harness (`examples/ah13/visual/baseline_capture.mjs`, the owner's `e2e/b7-adaptive/layers.mjs`); no screen-coordinate automation of the real mouse or keyboard without approval. In profile 0.3.1-q3.
- Next: the owner answers the three questions in `docs/AH_13_Q3_U2B_SCOPE.md`; U2b gets a frozen hidden test first. No further AI call is approved.
- Open investigation: edge click coordinates (`docs/AH_13_BASELINE_STATE.md`, update section). Fixture: `npm install --ignore-scripts` in a copy before use.
