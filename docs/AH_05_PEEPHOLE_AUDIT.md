# AH-05 Peephole Evidence Audit (P2B, P2C)

**Status:** executed 2026-12-29 against the local Peephole evidence directory, **read only**. This is an **audit of past evidence**, not a verification of a new run. Contract and trust model: [AH_05_PROFILE_CONTRACT.md](AH_05_PROFILE_CONTRACT.md). Tools: `profiles/peephole/` (profile, importer, audit, negative controls).

## 1. Scope and what was not touched

- Read only: the evidence group directories `P2B` and `P2C`, plus the `P1B` baseline logs and manifest they compare against. `P1A`, `P1C`, and `P2A` were inspected for structure but not imported (see section 7).
- Commit identity was expanded from the project's own short commit ids with `git rev-parse --verify` and `git diff --name-only` against the Peephole checkout (read-only commands; no `status`, no checkout, no index access). Nothing in the Peephole repository or in the working Claude session was modified.
- No evidence file was modified or deleted: after all runs the project's own SHA-256 manifests were re-checked (P2B 34 files, P2C 14 files, P1B 278 files: 0 mismatches). All outputs were written to a scratch directory outside the evidence tree.
- No gVisor, load, or other host test was run. No AI call was made.

## 2. Audit versus new-run verification

| | Audit of past evidence (this document) | Verification of a new run (workflow controller) |
| --- | --- | --- |
| Run id | synthetic `audit-<group>`; the original run ids are not agent-harness run ids | issued by the controller |
| Identity source | commits recovered afterwards from the project's own output files and the Git history | supplied by the operator before the run |
| Who produced the evidence | the project's earlier tooling; unknown to agent-harness | declared by the profile; must sit outside the agent's write scope |
| Evidence integrity | checked against the project's own manifests (SHA-256) | recorded and fingerprinted by the controller |
| Result meaning | "do the numbers the report states follow from the raw data, and do the claims meet the profile's policy?" | "may this run be marked COMPLETED?" |

An audit can disprove or support claims; it cannot make a past run satisfy a rule it was not run under.

## 3. What the importer does

For a group it (1) hash-checks every file listed in the group's manifest and reports files missing from or unlisted in it; (2) reads the raw per-run `events.jsonl` logs from the archive and the P1B baseline logs; (3) writes byte-identical copies of the raw files plus derived `ah.*` evidence (measurements per cell and metric, job results for every job of the candidate runs, a residue scan, test results parsed from the real-test transcripts) into a new directory; (4) turns every number in the project's analysis report into a structured claim (min, max, median for both sides and the improvement percent); (5) re-derives each report verdict with the project's own improvement rule; (6) states each required check as `PASS` with evidence, `FAIL`, or `NOT_RUN`. The verifier then runs with the profile's policy, never changed by the importer.

## 4. Results

### P2B (cp -a rootfs copy, candidate commit `2fdc434c`)

| Item | Result |
| --- | --- |
| Raw integrity | all manifest hashes match; no missing or unlisted file |
| Performance claims | **27 of 27** improvement percentages and **54 of 54** median/min/max statements recomputed from the raw per-condition data match the report (policy: integer percent, 0.05 absolute tolerance for the report's one-decimal rounding) |
| Verdict text | 27 of 27 verdicts (`IMPROVED`, `UNCONFIRMED ...`, `NOT DISTINGUISHABLE`, `WORSE`) re-derived with the project's rule; 0 mismatches. Reported sample counts and noise percentages also match |
| Jobs | 108 jobs in the candidate runs, 0 failed; the claim "no failed jobs" matches |
| Residue | every residue counter in every condition and in the before/after scans is 0; claim "clean" matches |
| Test transcripts | 5 real-test sections parsed per transcript (15, 5, 4, 1, and 13 tests, 0 failed, 0 skipped); the `M12` section is a rootfs build step with no test summary and is reported as unparseable, not as a pass |
| Harness exit codes | every run's `harness rc` and `run rc` is 0 |
| **Verifier verdict under the draft profile policy** | **`FAILED` (exit 1)**: 242 checks passed, 19 failed, 6 insufficient |

Why it is not `VERIFIED`:

1. **Tests and measurements belong to different commits.** The performance runs are at `2fdc434c`. The two real-test transcripts ran at `68f3ddbd` (differs from `2fdc434c` in one file, `scripts/perf/p1bBench.ts`) and at `a9a458b6` (three files: `docs/P2B_ROOTFS_COPY_RESULTS.md`, `docs/SANDBOX_DISK_SECURITY.md`, `scripts/perf/p1bBench.ts`). The strict policy requires one commit for all current evidence, so the verifier reports `COMMIT_MISMATCH` and cannot use the test evidence (`EVIDENCE_UNUSABLE`), which in turn leaves the `PASS` outcome without usable test evidence. By the Git diff the differences are a benchmark harness file and two documents; whether that is acceptable is the project owner's decision, not the tool's.
2. **Four required checks were not run in this group:** `format`, `lint`, `typecheck`, and the full unit-test suite (`unit-tests`). The P2B scripts contain the commands but no output of them; they are recorded as `NOT_RUN` and give `REQUIRED_CHECK_NOT_RUN` (insufficient evidence), never a pass.

### P2C (fix with size cache experiments, candidate commit `93fd0d53`)

| Item | Result |
| --- | --- |
| Raw integrity | all manifest hashes match |
| Jobs / residue | 54 jobs in the six runs, 0 failed; residue clean; harness exit codes all 0 |
| Test transcript | 5 sections (15, 5, 4, 1, 13 tests; 0 failed) at commit `965655f0` (differs from `93fd0d53` in `docs/SANDBOX_DISK_SECURITY.md` only) |
| Performance claims | **none verified**: P2C has no analysis report in the evidence directory (its comparisons are in the Peephole repository's documents, which were not read), so there are no report numbers to compare. Raw medians could be computed but were not compared with anything |
| Verdict | **`FAILED` (exit 1)** for the same two reasons as P2B (test commit differs from the measured commit; format, lint, typecheck, unit-tests not run) |

## 5. Negative controls

Each defect was inserted into a **temporary copy** (the importer's inputs only), the audit was re-run with the unchanged policy, and the result compared with an unmodified reference copy. The reference copy was audited at the test commit so that the genuine commit finding does not hide test-evidence defects.

| Inserted defect | Detected by | Result |
| --- | --- | --- |
| Performance improvement exaggerated (+35% written as +55%), report and manifest edited together | verifier `CHANGE_MISMATCH` | NOTICED (P2B) |
| Reported candidate median altered (15.3 to 11.3) | verifier `STAT_MISMATCH` | NOTICED (P2B) |
| A failed job exists in the raw logs while the claim says none failed | verifier `JOB_COUNT_MISMATCH` | NOTICED (P2B, P2C) |
| Failed job in raw logs, honest jobs claim, but outcome `PASS` | verifier `OUTCOME_CONTRADICTED` | NOTICED (P2B, P2C) |
| Raw archive modified without updating the manifest | importer `MANIFEST_HASH_MISMATCH` | NOTICED (P2B, P2C) |
| Raw makespan halved in one condition (manifest rewritten) | verifier `CHANGE_MISMATCH`, `STAT_MISMATCH` | NOTICED (P2B) |
| Test transcript edited to show 2 failures, outcome stays `PASS` | verifier `OUTCOME_CONTRADICTED`, `REQUIRED_CHECK_FAILED` | NOTICED (P2B, P2C) |
| Claimed passed-test count one higher than the evidence | verifier `TEST_COUNT_MISMATCH` | NOTICED (P2B, P2C) |
| Lint never ran but is reported `PASS` | verifier `CHECK_PASS_WITHOUT_EVIDENCE` | NOTICED (P2B, P2C) |
| p95 claimed from only 3 samples | verifier `PERCENTILE_SAMPLE_TOO_SMALL` | NOTICED (P2B) |
| Bundle commit differs from the evidence commit | verifier `EXPECTED_COMMIT_MISMATCH`, `COMMIT_MISMATCH` | NOTICED (P2B, P2C) |
| Evidence from another run presented under this run id | verifier `EXPECTED_RUN_ID_MISMATCH`, `RUN_ID_MISMATCH` | NOTICED (P2B, P2C) |

P2B: 12 of 12 defects noticed; P2C: 8 of 8 applicable defects noticed (the four report-based defects need a report). **Not covered by any control:** edits that keep raw data, report, and manifest mutually consistent; a forged `events.jsonl` replaced together with its manifest entry (the manifest is the project's own and lives beside the evidence); defects in evidence kinds the importer does not read.

## 6. What can be automated

| Automated deterministically by agent-harness | Still needs a person |
| --- | --- |
| manifest and hash checks of raw evidence; identity (run, commit) consistency | deciding whether a harness-only commit difference between tests and measurements is acceptable |
| recomputing medians, ranges, improvement percentages, verdicts, job counts, residue state, test counts | confirming that the project's manifest and the evidence directory were not replaced together |
| refusing percentile claims with too few samples; reporting never-run checks as not run | reviewing the profile (it is a draft) and setting it `APPROVED` |
| flagging report numbers the importer cannot re-derive (42 in P2B) | reading P2C's report in the repository and extending the importer |
| negative-control regression on temporary copies | running format, lint, typecheck, and the full suite (the missing evidence) |

## 7. Limits

- **Unsupported claims (42 in P2B):** 28 are same-session-control statements with n=2, below the profile's `minSamples` of 3 (the report itself labels them "indicative only"); the policy was **not** lowered to include them. 14 concern segment timings (`walk_ms`, `copy_ms`) that need `segments.jsonl`, which the importer does not read. Report sections not imported: R=1 single-job comparison, drift of the unchanged product, size-cache comparison.
- `P1A`, `P1B` (as a candidate group), `P1C`, and `P2A` were not imported; `P2D` and the earlier `P0-*`/`SEC-*` groups were not examined.
- Test results come from human-readable transcripts parsed with patterns (vitest summary lines and `rc=`); a transcript in another format would be reported as unparseable.
- "Residue clean" is derived from the counters the harness itself wrote; the importer did not inspect the host.
- The run window in the bundle is taken from event timestamps; timezone and clock correctness of the original harness are assumed.
- Commit expansion relies on the local Peephole checkout containing the referenced short ids; an ambiguous or missing id aborts the import rather than guessing.
- The audit verdict `FAILED` describes this evidence under this draft policy. It is not a statement that the Peephole change is wrong or that the numbers are unreliable: the performance numbers reproduced exactly.
