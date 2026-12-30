# RESUME (AH-12 done, awaiting owner)

AH-11 is merged (#20). AH-12 ran Cogic Q3 U1 once: see `docs/AH_12_Q3U1_RESULTS.md` (raw data `examples/ah12/results/`). Cogic draft PR #118 (new files only) is open and not merged. The controller verdict was FAILED because of a harness-profile defect (backslash paths in argv); the corrected checks, the 15/15 acceptance run and the review passed. 3 of 3 calls and 125,195 of 170,000 tokens are used: **no further AI call is approved**. Follow-up units U2 to U5: `docs/AH_12_Q3_FOLLOWUP_PLAN.md` (plan only).

Open harness item: reject or normalise backslashes in a command argv element (runner), with a test.
Scratch clones under `C:\dev\harness-runs\` (`cogic-ah12-q3u1`, `cogic-ah11-ref`); the reference implementation must never be shown to an agent.
