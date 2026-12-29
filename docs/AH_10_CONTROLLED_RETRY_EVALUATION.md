# AH-10 Controlled Retry Evaluation

Sections 1 to 7 are the design, **committed before the first real call of the pilot**. Results are appended as section 8; nothing above is edited afterwards.

## 1. Why this design

AH-09 could not test the AH-08 retry optimizations because no retry ran (and AH-09's C run was stopped by a step cap). Repeating whole development tasks is too expensive and mixes model variance with harness effect. This pilot isolates the retry call: both arms start from **the same pre-written failing code** and receive the same failure; only the context given with the retry differs.

## 2. Fixed failing state (not produced by an AI)

Peephole `main` `94dc11b2158327321056b6f2d447111f7ab3a278` (after the integrated P3A-1b/1c merge). One pre-written change removes the clamp in `services/preview-worker/workerLog.ts` (`Math.max(0, value)` becomes `value`) and is committed as the "failed attempt". Result: format, lint and typecheck pass, the unit suite fails with exactly one failing test (`tests/previewWorkerLog.test.ts`, "clamps a backwards clock to zero", `expected -50 to be +0`, location line 92). Both arms start from the same tree (git tree `164d18d4dd3e95bad308a9857a445ad7b4e5faaa`, runner tree digest `1db5f339af387b06...`), each in its own fresh clone with `npm ci --ignore-scripts` and `wxt prepare`.

Error type: **test failure** (a small function behaviour defect). Lint and typecheck failures are not covered by this pilot.

## 3. Arms

| | R1 (previous retry) | R2 (AH-08 excerpts) |
| --- | --- | --- |
| Session | new Claude Code session | new Claude Code session |
| Context | the full context pack again (`workerLog.ts`, `workerLoop.ts`, `previewWorkerLog.test.ts`, `ports.ts`; 21,849 bytes) | excerpt of the failing spot (lines 72 to 112 of the test, 1,722 bytes); the model may read other files with Read, Grep, Glob |
| Failure message | frozen text `examples/ah10/retry/frozen-feedback.txt` (SHA-256 `92ce9172...`) | the same text, byte-identical |
| Task text, tools, write scope (`workerLog.ts` only), model, limits | identical | identical |
| Prompt | 23,702 bytes, SHA-256 `0f561d9c7c518467167282e3b1097332cf2b88741edacfb9dda811717b7646d7` | 3,433 bytes, SHA-256 `4b90c55c6f8cbee8e67a63bffb930e574c4c71da0d7450dc88dbacb8faba2b97` |

R3 (session reuse) is **not run**: it needs separate approval, and per-call usage of a resumed session is only partly provable (see [AH_10_USAGE_ACCOUNTING.md](AH_10_USAGE_ACCOUNTING.md)).

The prompts are built with the controller's own functions (`build_pack`, `excerpt_pack`, the retry feedback text) by `examples/ah10/retry/run_pilot.py`; this is a driver, not the workflow controller, so controller-level behaviour (approvals, state ledger) is not part of this pilot. A code change made for this pilot (found by its dry run): `excerpt_pack` now also excerpts unchanged files that the first-attempt pack already showed (`also_readable`); before it, R2 would have fallen back to the full pack (`NOT_A_CHANGED_FILE`) and been identical to R1.

## 4. Controls

Same start tree, model (Claude Code default, recorded per call), subscription login only, tools Read, Grep, Glob, Edit, Write, write scope, hidden acceptance test, checks, limits; independent clones, neither arm sees the other's result; one call each; no retry. Order: R1 then R2. Limits per arm: 180 s, 50,000 known tokens (stream-monitored input-side cap; output tokens cannot be capped during a call, so a call can end above its share); pilot total 100,000 within the AH-10 ledger (150,000 and 3 calls, 28,227 already used by the Peephole review).

## 5. Hidden acceptance and success

`examples/ah10/retry/acceptance.test.ts` (5 tests; never shown to an agent). Validated before any run: the reference (`main`) passes 5/5; the defect fails 3; "no rounding" fails 2; "always 0" fails 2; one equivalent mutant (dropping the finite guard, which `now()` already makes redundant) survives by construction.

An arm **succeeds** if, decided by programs on its final tree: only `workerLog.ts` changed; `format`, `lint`, `typecheck` and the full unit suite pass through the runner and the Evidence Verifier says `VERIFIED`; the hidden test passes 5/5 and the tree is unchanged by running it; the call stayed within 180 s and 50,000 known tokens.

## 6. Measures, expectations, evaluation

Per arm: fresh input, cache read, cache write, output, visible thinking tokens; known tokens (cache reads never subtracted); host cost estimate and the estimate by class (implied weights fresh 2, read 0.10, write 4, output 10 USD per million); model requests, tool calls by name (extra reads are the "additional exploration"), prompt and pack bytes, time, changed files and lines, check results, usage sources agreeing or not.

**Expectation, stated before the run and not a result:** R2 sends about 20,000 fewer prompt bytes (roughly 5,000 tokens), which should lower the first request's cache write; the model may offset this by reading `workerLog.ts` itself (an extra request), so the net effect on tokens and cost may be small, zero or negative. A prompt-size drop without a token or cost drop will be reported as such.

**Evaluation:** efficiency is compared only if both arms succeed. Tokens and cost are reported separately, by class. A failed arm's tokens and time are reported in full. One run per arm says what happened once: no saving rate, no ranking, no statistical claim; the only decision drawn is whether a repeat is worth its cost (section 8).

## 7. Stop rules

Stop and report on: no stable failure at the start (dry run and the real run both check it), a ledger that cannot cover the call, an authentication problem or a non-subscription login, a call that hits the cap or the time limit (counted as a failed arm), a write outside scope. No repeat of any arm; no code, test or criterion change after this commit.

Frozen files (SHA-256, LF line ends):

| File | SHA-256 |
| --- | --- |
| `examples/ah10/retry/task.py` | `0c86aa375823b55d5217e8bf29e0f352a17c9bc54ad61e7c513a73eb9fc4fea5` |
| `examples/ah10/retry/acceptance.test.ts` | `3ae27718d1a1cfe8049fdb6d333ad0347f057bd13be920c733275ffe7ac6c43e` |
| `examples/ah10/retry/run_pilot.py` | `3149e50dea84f1699a0b9b47faf5c98debbd597c7f11c764fde0505fd19ace1d` |
| `examples/ah10/retry/frozen-feedback.txt` | `92ce9172586d58aace67682b46f26da07397ff0c29167f89257c770738bbb0b9` |
| `examples/ah09/sampling.py` | `291da1c4cafb4e2714e55052930da6043b97347a3578e8c8a490ed07ef30e0b1` |
| `examples/ah07/experiment/evaluate_clone.py` | `409dab7b05f1901e7d100b4cef37164c66b6b394c9c3d813af03170e1c806ba6` |
