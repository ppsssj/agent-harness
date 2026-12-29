# AH-05 Verification

Results observed on 2026-12-29 on branch `feat/ah-05-peephole-profile` (based on `main` after the merge of PRs #7 to #10). Design: [AH_05_PROFILE_CONTRACT.md](AH_05_PROFILE_CONTRACT.md). Real-evidence results: [AH_05_PEEPHOLE_AUDIT.md](AH_05_PEEPHOLE_AUDIT.md). **No AI call, gVisor test, or host-state change was made in AH-05.**

| Gate | Command | Result |
| --- | --- | --- |
| Unit and scenario tests, Windows (Python 3.11.9) | `python -W error::ResourceWarning -m unittest discover -s tests/python -p "test_*.py"` | **PASS**: 256 tests (`test_evidence` 61, `test_telemetry` 37, `test_cli` 11, `test_hosts` 49, `test_real_fixtures` 8, `test_workflow` 73, `test_peephole` 17) |
| Same, Linux (WSL Ubuntu 24.04, Python 3.12.3) | same with `python3` | **PASS**: 256 tests, 2 skipped (Windows-only) |
| Mutation check | `python tests/python/mutation_check.py` | **PASS** on Windows: 76 mutants, 76 killed, 0 survived (10 new: percentile sample size, job counts, residue state, PASS check without evidence, required checks, failed jobs under PASS, glob overlap, DRAFT profile, policy digest pin, write scope outside the profile) |
| Existing installer tests | `powershell -File tests/installer-tests.ps1` | **PASS**: 69 assertions |
| AH-02 and AH-04 demos | `python examples/ah02/run_demo.py`, `python examples/ah04/run_demo.py` | PASS (unchanged behaviour) |
| Real-evidence audit | `profiles/peephole/audit.py` on P2B and P2C | executed; results and verdicts in the audit document |
| Negative controls on temporary copies of real evidence | `profiles/peephole/negative_controls.py` | P2B 12 of 12 noticed, P2C 8 of 8 applicable noticed |
| Evidence untouched | project manifests re-checked after the runs | P2B 34, P2C 14, P1B 278 files: 0 mismatches |
| GitHub Actions for this branch | PR checks | see the final report; not claimed here |

Two defects of the new code were found by its own tests during development and fixed: the mutation harness initially did not exercise the profile code because the importer scripts inserted their own tools path ahead of `AH_TOOLS_DIR` (they now honour it), and the synthetic fixture exposed that a verifier policy treats identical derived documents as duplicate evidence, so the importer now registers identical derived content once.

## Limits

- The synthetic Peephole-shaped fixture used by the automated tests reproduces the structure and the report format the importer reads; it does not prove that the importer handles every file in the real evidence directories. The real audit covers P2B and P2C only.
- The importer, audit, and negative-control scripts are not covered by the mutation check (it mutates `tools/` only).
- The negative controls edit the importer's inputs. They do not cover forgeries that keep raw data, report, and the project's manifest mutually consistent.
- Draft profile: paths, commands, role scopes, and resource limits are observations, not owner-approved facts.
- Windows and Linux were both run locally; Python 3.12 on Windows and 3.11 on Linux are covered by CI only.
