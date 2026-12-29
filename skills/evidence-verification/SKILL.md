---
name: evidence-verification
description: Submit structured claims with hashed evidence to the deterministic evidence verifier and report its verdict instead of self-assessing completion.
---

# Evidence Verification

## Use when

A run produced measurable or checkable results (test counts, benchmark samples, artifacts) and a report will claim an outcome from them, especially when another agent produced the work or the numbers will be quoted.

## Do not use when

No claim depends on recorded results, or the change only needs the project's ordinary gates; use [verification](../verification/SKILL.md) for choosing and running those gates. This skill does not replace it: `verification` decides which project checks to run and records their status; this skill proves that a *reported* outcome matches recorded evidence.

## Inputs

The agent-harness checkout that provides `tools/ah.py` (ask for its location; never assume it), the run's raw result files, the run's own identity, and a runId and commit SHA supplied from outside the bundle (by the user or the run controller, not by the agent being checked).

## Workflow

1. Record raw results as files while the run happens (test results, measurement samples), each with the runId and commit that produced them. Do not retype numbers from memory.
2. Write the evidence bundle: identity, run status and exit code with start and finish times, one entry per evidence file with its relative path and SHA-256, and the structured claims. Claims are `outcome`, `tests`, `measurement_summary`, and `change`; they carry the same numbers the report will quote.
3. Take the expected runId and commit from the user or controller, not from the bundle, and pass them to the verifier. Without them the verifier reports that identity is not anchored.
4. Run `evidence verify` with `--report json`, write the result outside the evidence root, and read the status and exit code. Use a project policy file when the project defines required claims or evidence kinds.
5. Only exit code 0 (`VERIFIED`) supports a completion statement. For `FAILED`, `INSUFFICIENT_EVIDENCE`, `INTERRUPTED`, or an input error, do not declare the work complete; report the status and the failure reasons, then fix the cause or the evidence and verify again with fresh results.
6. Write the report from the verifier result with [evidence-verification-report.md](../../templates/evidence-verification-report.md); copy the status and recomputed numbers, never restate them from the original claims.

## Stop conditions

Stop when the verifier returns a status with its reasons, or when it cannot run (report that it was not run). Do not retry with edited evidence to obtain a pass, and do not change the policy to make a failure disappear without saying so.

## Output and verification

A report that states the verifier status, exit code, failure reasons, recomputed values, the identity source (anchored or not), and what the verifier does not cover. A reviewer's approval, an agent's confidence, or a successful host run is never a substitute for the verifier result. Verified means: given these files, the structured claims are consistent with them; it does not prove the evidence is authentic or the tests are good.

## Related

[verification](../verification/SKILL.md), [implementation](../implementation/SKILL.md), [pr](../pr/SKILL.md)
