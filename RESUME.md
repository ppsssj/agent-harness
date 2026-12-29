# RESUME (AH-11, paused after the Mocha parser)

Branch `feat/ah-11-cogic-adoption` (from `main` `1982ea0`, which contains AH-10 and the `head.json` fix). **Nothing is pushed and no PR exists for AH-11 yet.** No AI call was made in AH-11 and none is approved for it yet.

## Done

- PR #19 (AH-10) merged as `1982ea0`. Its CI passed on `4ae5ba5`. Raw AH-10 data is in `examples/ah10/results/`. The cost drop of the excerpt arm is 45.9 % by the stored numbers (0.0565352 to 0.0305831 USD); the owner wrote 45.8 %. Record it as one observed single comparison.
- `head.json` PermissionError (fixed in #19): reproduced by `tests/python/test_atomic_write.py` (a holder longer than 3 s), jittered retry up to 10 s in `workflow/ledger.py`. **The CI holder was never identified; the flake is mitigated, not proven gone.**
- Cogic read-only survey: development branch `feat/post-study-preparation` `d49af85` (63 commits ahead of v0.3.0, no research path changed); 24 open PRs (earlier "25" was a miscount); none merged into the branch. `docs/AH_11_COGIC_ADOPTION_PLAN.md` (from AH-10) says 25: correct it.
- `docs/AH_11_SURVEY_REQUIREMENTS.md` (Q1 to Q5, Evidence/Problem/Decision/Rationale/Acceptance/Validation) written, uncommitted until the next commit below.
- Mocha parser: `parse_mocha` in `tools/agent_harness/runner.py` (generic summary parser, "mocha" added to PARSERS), test `test_mocha_summaries_...` in `tests/python/test_runner.py` with two real Mocha output fixtures, 2 new mutants in `tests/python/mutation_check.py`. Related tests pass (72 tests: runner, peephole, usage accounting, atomic write).
- `profiles/cogic/profile.json` (DRAFT, valid): `unit-tests` uses the mocha parser; the policy no longer carries Peephole evidence kinds.
- Q3 unit 1 prepared under `examples/ah11/q3u1/`: `acceptance.test.ts` (15 tests, hidden), `run_acceptance.py`. Validated on a reference implementation (15/15) against 14 deliberate defects: 13 killed, 1 equivalent (spreads merged ignoring names). The reference implementation lives only in the scratch clone `C:\dev\harness-runs\cogic-ah11-ref` (branch `scratch/ah11-q3-u1-ref`, file `src/shared/jsxPropsProjection.ts`, untracked); **copy it into the repo (e.g. `examples/ah11/q3u1/reference/`) before that directory is cleaned.**

## Not done

1. `docs/AH_11_Q3_PROPS_SPEC.md` not written: units U1 (pure projection `src/shared/jsxPropsProjection.ts`, first task), U2 (WebGL detail label), U3 (React Flow), U4 (Inspector uses the same projection), U5 (visual check and frame-time on the same machine); write scope, Context Pack (`protocol.ts` JSX types, `Inspector.tsx` `JsxPropsList`, `analyze.ts` 2880 to 2960), the pre-run report asked for in Phase 6 (see below). Task text (`task.py`) for U1 and the SHA-256 freeze of task, acceptance test and runner are not done.
2. Pre-registration commit and push, before any model run.
3. Full verification: all Python tests, installer tests, mutation check (about 25 minutes, background).
4. Push, AH-11 Draft PR, CI check; fix the Cogic plan miscount (25 to 24).
5. Final report in Korean.

## Pre-run report to give the owner (Phase 6), draft numbers, not approved

Target: new file `src/shared/jsxPropsProjection.ts` and its test only (no analyzer, no `GraphPayload`, no renderer). Expected calls: 1 implementation, at most 1 retry, 1 review; AH-10 calls cost about 34,000 to 108,000 tokens each, so propose a cap of 170,000 known tokens for the task and 600 s per group; the review is needed (a new shared module read by two renderers). Verification time: `tsc --noEmit` 5 s, root lint 5 s, the acceptance run under 1 minute; no VS Code host test is needed for U1. System load: low. Research impact: none (new file in the development branch only; frozen v0.3.0 and survey build untouched).

## Resume order (tomorrow)

1. `git checkout feat/ah-11-cogic-adoption`; `git status` (expect the files listed above uncommitted if the commit below failed).
2. `cd tests/python && python -m unittest test_runner test_peephole` to confirm the parser state.
3. Copy the reference implementation into the repo; write `task.py` and the Q3 spec; freeze hashes; commit.
4. Full tests, installer tests, mutation check (background), then push, Draft PR (do not merge), CI.
5. Report to the owner and ask for approval of the Q3 U1 calls before any model run.

## Safe state

No background process is running. The Cogic repositories and checkouts were only read; the scratch clone is under `C:\dev\harness-runs\`. Nothing outside this repository and `C:\dev\harness-runs\` was changed.
