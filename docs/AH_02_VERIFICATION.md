# AH-02 Verification

**Status:** results of checks run on 2026-12-29 against branch `feat/ah-02-evidence-telemetry`. Everything below was observed in this session unless marked otherwise. See [AH_02_IMPLEMENTATION.md](AH_02_IMPLEMENTATION.md) and [AH_02_CONTRACT.md](AH_02_CONTRACT.md).

## Environments

| Environment | Python | Observed |
| --- | --- | --- |
| Windows 11, native | 3.11.9 | Full suite, mutation check, demo, installer tests |
| WSL Ubuntu 24.04 (Linux 6.18, WSL2) | 3.12.3 | Full suite, mutation check, demo (repository read from the Windows drive mount; temporary fixtures written on the Linux filesystem) |
| GitHub Actions (Ubuntu and Windows, Python 3.11 and 3.12) | 3.11, 3.12 | Observed after the PR was opened: `python-tests` PASS on all four matrix cells (ubuntu 3.11, ubuntu 3.12, windows 3.11, windows 3.12), including the mutation check and demo; existing installer jobs (`windows-powershell`, `windows-pwsh`) PASS |

## Results

| Gate | Command | Result |
| --- | --- | --- |
| Unit tests, Windows | `python -W error::ResourceWarning -m unittest discover -s tests/python -p "test_*.py"` | **PASS**: 94 tests (`test_evidence` 47, `test_telemetry` 37, `test_cli` 10), 0 skipped |
| Unit tests, Linux (WSL) | same command with `python3` | **PASS**: 94 tests, 1 skipped (the Windows-junction test, Windows only) |
| Mutation check, Windows | `python tests/python/mutation_check.py` | **PASS**: 21 mutants, 21 killed, 0 survived |
| Mutation check, Linux (WSL) | same | **PASS**: 21 mutants, 21 killed, 0 survived |
| Demo | `python examples/ah02/run_demo.py` | **PASS** on both; same verdicts on Windows and Linux |
| Cross-OS equality | committed golden outputs in `examples/ah02/expected/` compared by `test_results_match_goldens` | **PASS** on both |
| Existing installer tests | `powershell -File tests/installer-tests.ps1` | **PASS**: 69 assertions, exit 0 (same count as the AH-01 baseline) |
| Diff hygiene | `git diff --check` | see "Final checks" at the end |
| Existing files changed | `git diff --name-status c9d3337..HEAD` | Only `README.md` modified (one added section); `skills/`, `scripts/`, `tests/installer-tests.ps1`, `AGENTS.md`, `CLAUDE.md`, and the installer workflow are untouched |

Symlink and junction tests ran on Windows (symlink creation was permitted in this session) and on Linux (symlink). On a machine where symlink creation is denied those tests skip rather than pass silently.

## Negative controls

Each is an automated test that must produce the stated verdict; all pass.

**Evidence verifier**

| Case | Expected | Result |
| --- | --- | --- |
| Failed test exists, report says PASS | `FAILED` `OUTCOME_CONTRADICTED` | PASS |
| False aggregate (claimed passed 12, evidence 10) | `FAILED` `TEST_COUNT_MISMATCH` | PASS |
| Missing test count in claim | `INPUT_INVALID` (exit 2) | PASS |
| Non-zero exit code, report says PASS | `FAILED` | PASS |
| Missing exit code on completed run | `INSUFFICIENT_EVIDENCE` | PASS |
| Interrupted run | `INTERRUPTED` (exit 4); a PASS claim on it is `FAILED` | PASS |
| Evidence from another runId / another commit | `FAILED` `RUN_ID_MISMATCH` / `COMMIT_MISMATCH` | PASS |
| Stale baseline whose declared origin differs from file | `FAILED` | PASS |
| Caller-supplied expected runId/commit differ from bundle | `FAILED` | PASS |
| Duplicate id, duplicate path (case/separator variants), identical content under two ids | `FAILED` (three distinct codes) | PASS |
| Report median differs from raw samples | `FAILED` `STAT_MISMATCH` | PASS |
| Inflated improvement (35% claimed, 20% recomputed) | `FAILED` `CHANGE_MISMATCH` | PASS |
| Tolerance boundary (20.01 passes, 20.02 fails) | exact boundary | PASS |
| Regression reported as negative percent; even-count median | exact `Decimal` result | PASS |
| Baseline median 0 | `FAILED` `BASELINE_ZERO_OR_NEGATIVE` | PASS |
| SHA-256 mismatch after the file was changed | `FAILED` `HASH_MISMATCH` | PASS |
| Required evidence file missing | `INSUFFICIENT_EVIDENCE` | PASS |
| Dangling evidence reference; wrong evidence kind | `INSUFFICIENT_EVIDENCE`; `FAILED` | PASS |
| No claims; required claim or kind missing; identity required but not supplied | `INSUFFICIENT_EVIDENCE` | PASS |
| Malformed JSON, NaN, Infinity, `-Infinity`, `1e999999`, duplicate keys, negative / string / float / boolean counts, total mismatch, non-numeric samples | `FAILED` `EVIDENCE_CONTENT_INVALID` (evidence file) or `INPUT_INVALID` (bundle) | PASS |
| 15 bundle shape errors (unknown field, typo field, wrong types, bad timestamps, bad SHA ...) | `INPUT_INVALID` | PASS |
| Paths: `..`, nested `..`, absolute POSIX/Windows, drive-relative, UNC, backslash traversal, `.`/empty segment, reserved name, trailing dot, `:stream`, control char, empty, directory as file | `FAILED` `PATH_NOT_ALLOWED` / `EVIDENCE_NOT_REGULAR_FILE` | PASS |
| Symlinked file, symlinked directory, Windows junction | `FAILED` `PATH_NOT_ALLOWED` | PASS |
| Oversize evidence | `FAILED` `EVIDENCE_TOO_LARGE` | PASS |
| Verifier leaves evidence bytes and mtimes unchanged; `--output` inside the evidence root refused | PASS | PASS |

**Telemetry**

Normal Claude and Codex conversion; true `0` versus `UNKNOWN`; missing result event; truncated final line; malformed middle line; `turn.failed`; started-but-uncompleted turn; missing usage keys; cached tokens greater than input (`SEMANTICS_CONTRADICTED`); Claude running totals not summed (0.03, not 0.04); repeated event with the same `uuid` counted once; the same source supplied twice to `summarize` rejected; Codex cumulative versus incremental assumption; cumulative decrease; cache tokens not double counted (Codex uncached 315 = 24763 - 24448; Claude total derived from separate classes); unknown model; multiple models; model missing from the price table; no price table; price table not yet effective; priced token class with unknown count; unspecified price class; explicit `null` price class; reasoning without declared billing; actual billed cost never fabricated or equal to the estimate; currencies and price versions kept in separate buckets; partial totals reported as `PARTIAL` with known/total counts; all-unknown total reported `UNKNOWN`, not `0`; tampered record shapes rejected; no floats in serialized records (exact decimal strings such as `0.0219`). All pass.

## Mutation check (kill rate)

Twenty-one one-line mutants applied to a temporary copy of the tools; the suite must fail for each. They disable: hash comparison; failed-test, exit-code, run-id, commit, expected-run-id, statistic, change, count, baseline-zero, and duplicate-content checks; traversal, absolute-path, and symlink rejection; Codex cache subtraction; Claude running-total handling; billed-cost fabrication; unknown-to-zero coercion; duplicate record rejection; incomplete-log detection; price-date check. **21 of 21 killed on both Windows and Linux.** The script also refuses a mutant whose pattern is not found exactly once; this caught a real defect during development (below).

## Defects found by the tests during development (fixed)

1. Windows-style backslash path separators were not split, so `..\x` was inspected as one segment. A traversal test caught it; fixed by splitting on both separators.
2. `NaN`/`Infinity` on the last line of a log was misclassified as a truncated line (incomplete) instead of rejected; only plain JSON syntax errors now count as truncation.
3. A scripted edit duplicated part of `telemetry.py`; the mutation script's "pattern must be unique" check detected it, and the dead duplicate was removed.

## Verifier runtime (synthetic, informational only)

Windows, Python 3.11.9: a bundle with 3 evidence files of 5 samples each, 200 runs: median 12.7 ms, maximum 20.6 ms. Two evidence files of 100,000 samples each, 5 runs: median 181 ms, maximum 208 ms. These are timings of this program on synthetic data. They say nothing about AI productivity, token savings, or cost reduction, and no such effect was measured.

## Follow-up fixes after this document was first written

An AH-03 review found three defects, fixed in follow-up commits on this branch: F1 a bare `PASS` claim with no evidence was `VERIFIED` (now needs usable current `test-results`, policy `passRequiresEvidenceKinds`); F2 an unexpected exception exited 1, indistinguishable from `FAILED` (now exit 70); F3 zero-test or all-skipped results satisfied `PASS` (now needs `passRequiresMinPassedTests`, default 1). The result also carries `policyDigest`. The test and mutant counts above are from the original AH-02 state; the current counts (101 tests, 24 mutants on this branch at the time of the fix) are in `AH_03_VERIFICATION.md` and `AH_04_VERIFICATION.md`.

## Limits and what is not verified

- **Real-output compatibility is unverified.** All Claude and Codex inputs are synthetic and written from the documented shapes (Claude Code `--output-format json` result fields, Agent SDK cost-tracking page, Codex `exec --json` event example). Fixture-based compatibility is tested; compatibility with output from actual Claude Code and Codex releases is **not tested** because no headless run was allowed or performed. Real output may carry additional or differently named fields.
- Codex `input_tokens` including cached tokens, incremental per-turn usage, and `reasoning_output_tokens` being part of billed output are **inferences/assumptions** (recorded in each record's warnings and `accumulation`).
- Plan-limit consumption and invoices are not observable from either CLI's output; those fields are always `UNKNOWN`.
- The prices in the example table are invented; no real price list is encoded anywhere.
- Trust: a producer who fabricates raw data, hashes, and identity consistently passes (see contract section 8); an out-of-band `--expect-run-id/--expect-commit` narrows but does not remove this. Hardlinks, alternate data streams, signing, and post-read races are not addressed.
- Goldens are outputs of the code itself at generation time: they detect platform or accidental change, not original correctness (the negative-control tests carry that role).
- Local Windows runs used Python 3.11.9 and local Linux used 3.12.3; the other interpreter/OS pairs were observed only through CI.
- Not measured, by instruction: token or cost savings, AI automation productivity.
