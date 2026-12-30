# AH-18 step 0: real stream guard check, result (1 call, as approved)

Run `ah18-guard-1`, 2026-12-30 22:01, scratch project outside every product and evidence folder, subscription login (`claude.ai`, plan pro), harness commit `33f86e0` (engine identical to the CI-passed head `8140f9b`; only a setup script was added). Raw ledger and logs: `C:\dev\harness-runs\ah18-guard\` (not in the repository).

## Result: the guard was NOT exercised. The check does not verify the stop.

| Observed | Value |
| --- | --- |
| Call | 1 (approved 1), SUCCEEDED, 11 s, model `claude-sonnet-5-5` |
| Responses / tool calls | 4 / 3 (Read x3, one per call as asked) |
| Context per response (input side) | first 6,409 ... last 7,114; sum 27,008 = the host's reported total input (the stream reading reconciles exactly again) |
| Known tokens (confirmed, not UNKNOWN) | **27,281**: fresh 8, cache read 23,695, cache write 3,305, output 273; host cost estimate 0.0183 USD |
| Cap in force | per call 40,000 (predicted mode), total 80,000 |
| Predicted-stop condition | completed total + last response > 40,000; the closest point was after response 3: about 19.9k + 7.1k = 27k. Never near the cap |
| Stop, UNKNOWN record, observed lower bound, overshoot | **not observed** (no stop occurred; `partialUsage` null; usage confirmed) |
| `context_warning` event | recorded (`FEWER_THAN_6_RESPONSES_FIT`) |
| Product/scratch files | unchanged (git status clean); budget 27,281 of 80,000 |

## Why the premise was wrong, and what else it shows

- The plan assumed a first context of 14-24k tokens (from AH-09, AH-15, where the prompt and pack were large). With a 318-byte prompt and no pack the first context was **6,409**; the three tiny files added about 0.3k each. A 40,000 cap was simply too high for this read-only task.
- The pre-call estimate (`bytes/4 + 12,000`) gave 12,079 for a first context of 6,409: it overstates a minimal call by about 5.7k because the fixed 12,000 overhead is not a constant. It is labelled an estimate and was not changed (engine frozen); it can only err toward warning too early.
- The run ended FAILED for a reason outside the guard: the scratch profile's `unit-tests` command (`unittest discover -s tests -t .`) exited 1 (setup flaw in my scratch project, no `tests/__init__.py`). The model's call itself succeeded. This is a defect of the check's setup, reported as such.
- No second call was made.

## What remains unverified

The real stop point, the UNKNOWN record with a lower bound after an actual stop, the overshoot of a real stop, and whether a stopped call keeps its partial work with a real host. Replays of recorded streams and unit tests still stand; a new real run does not exist.

## Option (not run, needs a new approval)

Repeat the same scratch task with `perCallMaxTokens` 15,000 and total `maxTokens` 30,000 (profile command fixed). From the numbers above the prediction fires after response 2 (about 13k + 6.6k > 15k); expected 13-20k tokens, 1 call, about 5 minutes. Hard bound for approval: 30,000.

---

# Second check (owner-approved: 1 call, per call 15,000, total 30,000): the guard stopped the call

Run `ah18-guard-2`, scratch project with the unit-test setup flaw fixed (`tests/__init__.py`), harness head `982621f` (+ the setup script change only), same prompt and model as the first check. Raw ledger: `C:\dev\harness-runs\ah18-guard2\`.

| Observed | Value |
| --- | --- |
| Stop | **yes**: `STREAM_PREDICTED_TOKEN_CAP`, after the **2nd** completed response (3.5 s), 2 tool calls (Read) |
| Observed lower bound | **13,057** input-side tokens (2 responses; first context 6,420); recorded in `partialUsage` (`STREAM_LOWER_BOUND_OUTPUT_UNKNOWN`) |
| Rule that fired | completed total 13,057 + last response about 6.6k > 15,000 |
| Final usage of the call | **UNKNOWN** (no result event; known tokens 0 are *not* a measurement: `unknownUsageCalls` 1, cost unknown) |
| Cap miss | observed lower bound minus cap = **-1,943** (under the cap). The true figure is not known: the response in flight when the process was killed, and the output tokens, are not observable |
| Retry | none (`STREAM_PREDICTED_TOKEN_CAP` is non-retriable); run state FAILED with that reason; no further call |
| Files | no tracked file changed; the only untracked item is `tests/__pycache__/`, created by my own pre-run `unittest` check, not by the model |
| Budget | at most 13,057 observed of 30,000 approved; true consumption UNKNOWN |

What this verifies for real: the predicted stop fires from the live stream before the response that would cross the cap; the call is recorded UNKNOWN with the observed lower bound; the run does not retry. What it does not: the exact consumption of a stopped call, the behaviour when work is half done (no writes occurred), the block of a *following* call by the UNKNOWN rule (unit-tested, not exercised with a real host here), and any guarantee of a hard ceiling. A call that was about to finish can be stopped by this rule (documented trade-off).
