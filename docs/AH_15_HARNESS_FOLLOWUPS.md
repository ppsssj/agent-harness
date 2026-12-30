# AH-15: harness follow-ups found in the U2b work (recorded, not built)

Kept apart from the Cogic product work. Nothing here is implemented in this stage, and no comparison experiment is run for it.

| # | Finding (evidence) | Proposed improvement | Size |
| --- | --- | --- | --- |
| 1 | A large pack gives no warning: the first U2b call started with a 34 KB pack inside a 41 KB prompt and 23,786 tokens of context, then re-sent it eight times (`AH_15_TOKEN_ANALYSIS.md`) | before the first call, report the context size and `contextTokens x expectedResponses` against the budget; refuse or warn when one response would cost more than a set share of it | small |
| 2 | No per-call token budget: `stepMaxTokens` is only checked between calls; the stream cap is the whole remaining total, so one call can take everything and leave nothing for the review | a per-call stream cap (`stepMaxTokens` also as the monitor's limit, with the review's reservation subtracted) | small |
| 3 | The stream guard fires only after the crossing response has been paid: overshoot up to one response's context (observed 45,285, 18 %) | report the maximum overshoot in the pre-run report (context size is known); optionally stop on a prediction (completed total plus the last response's context) instead of on the completed total | small |
| 4 | A stopped call is recorded `UNKNOWN` with the observed lower bound only inside the host result | write the observed lower bound, the number of responses and the stop reason into the ledger summary and the usage report line | small |
| 5 | Resuming a half-finished implementation means rebuilding the context by hand (commit the partial work, list what exists, say what remains) | a helper that, for a run stopped by the guard, commits the partial diff on a branch, lists the files that changed with their hashes and the checks they pass, and writes the "already done, do not redo" paragraph | medium |
| 6 | A heavy command in a profile raised a gate even when optional (fixed in PR #25) | done | done |
| 7 | An unmodified-product run is the only validation the screen acceptance had; its positive path has none | a reference wiring (or a recorded fixture of the diagnostic output) so that a UI acceptance can be validated against deliberate defects like a unit acceptance | medium |

Not done now: items 1 to 5 and 7. The owner decides if and when.
