# AH-10 Usage Accounting

## 1. The four quantities that must never be mixed

| Quantity | Where it comes from | In the harness |
| --- | --- | --- |
| One model request | one assistant message of the stream (`message.usage`, deduplicated by message id) | `trace` (requests, per-request context, cache read and write) and the stream monitor |
| One CLI execution | the `result` event: `usage` (this run) and `modelUsage` (per model; **the whole conversation when the session was resumed**) | telemetry record of the call |
| A whole session | the sum of its executions; the CLI reports it in `modelUsage` and `total_cost_usd` of the last resumed run | not summed by the harness; recorded as a warning |
| A whole workflow | the sum of its calls | `workflow usage` totals, the ledger of the experiment |

Established from preserved raw logs (AH-08 and AH-09) and from the public documentation read for AH-09 (sessions, headless mode, caching; local CLI 2.1.330 `--help` for `--resume`, `--session-id`, `--no-session-persistence`): the sum of the stream's distinct responses equals the result's `usage` for a fresh call; for a resumed call the result's `modelUsage` and `total_cost_usd` were exactly the earlier turns plus this run (S2: 37,667 against 21,078 + 16,589).

## 2. What changed

- **Both sources are kept, neither is corrected into the other.** When the two disagree the telemetry record carries `usageSources` (`modelUsage` and the result's own `usage`, input and output); when they agree nothing is added, so every existing result and golden example keeps its exact shape. The reported call usage stays the host's `modelUsage` figure (compatible, conservative); `MODEL_USAGE_EXCEEDS_RUN_USAGE` (and the new `MODEL_USAGE_BELOW_RUN_USAGE`) say when the two sources differ.
- **`workflow usage` shows the disagreement:** per call `usageSourcesAgree`, `perRunKnownTokens` (the result's own figure, shown separately, never substituted), `sessionId`; totals count `usageSourceDisagreementCalls`. Existing fields and totals are unchanged.
- **An interrupted call keeps what its stream showed.** A call stopped by a timeout, a cancel or the stream cap keeps its final usage UNKNOWN (so budgets still block on it), and its result now carries `partialUsage` (`observedInputSideTokens`, responses observed, basis "STREAM_LOWER_BOUND_OUTPUT_UNKNOWN"); the report sums these separately as `partialObservedInputSideTokens`, never into `knownTokens`.
- Cache reads and writes were already separate; estimate against billing was already separate (`hostReportedEstimate`, "not billing"); UNKNOWN was already never zero. Request and session identifiers: the stream message id is the request key in the dedup, `sessionId` is recorded per call.
- Not done: no attempt to repair `modelUsage` by subtraction (when the sources disagree the harness reports it and does not guess which one the user wants).

Tests: `tests/python/test_usage_accounting.py` (7 cases), the stream-cap test in `test_adaptive.py` (partial usage), 5 new mutants. The partial-usage test fails on the previous code (no `partialUsage`).

## 3. Correction record for AH-09 (raw data not edited)

- `examples/ah09/results/session/session-experiment-result.json`, S2 retry: the field `resultUsageCoversMoreThanThisRun` is `false`, but the result's `modelUsage` did cover the whole conversation (37,667 tokens against the call's own 16,589). The flag compared `modelUsage` with the stream sum in a way that did not detect it; the figures in the doc (16,589; 0.0127 USD) come from the result's per-run `usage` and equal the stream sum plus output (15,884 + 705). The raw file's `knownTokensCounted` 102,614 is the conservative count.
- AH-09 figures were checked against the raw data again for AH-10: C 108,830 / 0.1965798 / 132,079 ms and D 108,085 / 0.2636843 / 142,500 ms, and the per-request tables, match the documents.

## 4. Session reuse

**Not enabled as a product feature.** A resumed call's own usage is provable only from the result's `usage` and the stream (two sources that agree here), while `modelUsage` and cost are cumulative; the harness still refuses `--resume`. Enabling it would need the per-run figures as the accounting basis, a recorded session id and transcript hash, and the experiment in AH-10 R3 with separate approval.
