# AH-05 Project Profile Contract and Trust Boundary

**Status:** implemented (validator, CLI, workflow gate) and exercised on a draft Peephole profile. Companion documents: [AH_05_PEEPHOLE_AUDIT.md](AH_05_PEEPHOLE_AUDIT.md), [AH_05_WORKFLOW_PILOT_PLAN.md](AH_05_WORKFLOW_PILOT_PLAN.md).

## 1. What a profile is

A profile (`ah.profile.v1`, a JSON file) is the **project-owned definition of what "verified" means** for one project. agent-harness core contains no project-specific logic: it validates the profile, derives the verification policy from it, pins that policy by digest, and refuses workflow specs that would let an agent weaken it. Project-specific parsing (how raw evidence becomes `ah.evidence.v1`) lives in an *importer* next to the profile, outside `tools/`.

| Section | Required | Content |
| --- | --- | --- |
| `schemaVersion`, `profileId`, `version`, `status` | yes | `status` is `DRAFT` or `APPROVED`. Only the project owner sets `APPROVED`; `check-spec` refuses a `DRAFT` |
| `evidence.policy` | yes | an `ah.policy.v1` object: required claims, evidence kinds, named checks, minimum samples, tolerances, rounding. `requiredKinds`/`requiredChecks`, when present, must equal the policy's (one source of truth) |
| `commands` | no | which command produces which evidence kind, whether it is heavy, its time limit. Informational in AH-05: nothing executes them |
| `performance` | no | baselines, metrics (direction, unit, source), and the improvement rule, so that verdict text can be re-derived from raw data |
| `resourceLimits` | no | positive numbers the harness guards against (memory, swap, pressure, run time) |
| `approvals.required` | yes | actions that need a recorded human approval, each with a reason |
| `roles` | yes | for planner, implementer, reviewer, verifier, reporter: read globs, write globs (implementer only), tools |
| `protected.globs` | yes, non-empty | verification inputs no agent may write: baselines, verification scripts, the profile and policy, evidence |
| `importer` | no | name and script of the project's importer |

## 2. Digests

`ah profile digest` prints two SHA-256 values: the **profile digest** (canonical JSON of the whole profile) and the **policy digest** (canonical effective policy, identical to the `policyDigest` the verifier puts in every result). The project owner records the policy digest in the workflow spec as `verify.requiredPolicyDigest`; the controller then refuses to create the run if the policy it loads differs, and re-checks the digest before every verification.

## 3. Trust boundary: how an implementing agent is kept from rewriting "success"

| Attack | Defence | Strength |
| --- | --- | --- |
| Edit the policy (fewer required checks, lower thresholds, bigger tolerances) | The controller reads the policy itself, pins its digest at run creation, rejects a mismatch with the operator's `requiredPolicyDigest`, and blocks the run if the file changes mid-run. The spec loader rejects a policy file inside the implementer's write scope. `profile check-spec` refuses a spec that does not pin the profile's policy digest | **Enforced** by code, assuming the policy file lives where the agent cannot write |
| Edit the profile | `profile_digest` is compared with a digest supplied by the owner (`--expect-profile-digest`, `--profile-digest`); a changed profile fails the comparison. A `DRAFT` profile is refused | **Enforced** when the owner supplies the digest out of band; otherwise the profile file is trusted as given |
| Write baselines, verification scripts, evidence, or the profile through the implementer's write scope | `validate_profile` rejects an implementer write glob that may overlap a protected glob; `check-spec` requires every spec write glob to be listed in the profile and not overlap a protected glob (conservative overlap test: "unsure" counts as overlap). The adapter additionally reports any write outside the scope after the run | **Enforced** for the spec and the profile; the post-run write check is detection, not prevention |
| Fabricate or edit evidence | Evidence is read by the verifier from a root the controller names; hashes, run id, commit, and policy identity must match values the controller supplies, not values in the bundle. Raw evidence of past runs is checked against the project's own manifests by the importer | **Detects inconsistency and change**; does not prove authenticity. An agent that can write the evidence root can write a consistent forgery |
| Claim a never-run check passed | `check` claims need evidence; required checks that were not run give `INSUFFICIENT_EVIDENCE` | **Enforced** |
| Skip or relax steps through the shell | Shell is not granted unless the spec asks for it, and `check-spec` refuses a shell grant until the profile supports it | **Enforced** at spec time; host-level limits are those of AH-03 |

What a profile **cannot** do: it cannot make a directory unwritable. The profile, policy, baselines, evidence root, and controller state directory must be placed (by the project owner) outside every directory an agent can write, with OS permissions that enforce it. The tooling detects violations it can see; it does not replace that.

## 4. CLI

```text
python tools/ah.py profile validate PROFILE            # strict validation, prints both digests
python tools/ah.py profile digest   PROFILE            # JSON with profileDigest and policyDigest
python tools/ah.py profile policy   PROFILE [--output FILE]   # the policy as a standalone ah.policy.v1 file
python tools/ah.py profile check-spec PROFILE SPEC [--expect-profile-digest D]   # exit 0 ok, 5 refused
python tools/ah.py workflow plan|run|resume SPEC ... --profile PROFILE [--profile-digest D]   # refused (exit 5) if check-spec would refuse
```

## 5. Verifier additions made for project audits (generic, in core)

Real project evidence needed claims the AH-02 verifier did not have. They are generic, not Peephole logic:

| Addition | Meaning |
| --- | --- |
| evidence kind `job-results` + claim `jobs` | counts of succeeded and failed jobs recomputed from job records; a `PASS` outcome is contradicted by any failed job |
| evidence kind `residue` + claim `residue` | leftover-resource scan (`name`, `count`, optional `structural`); clean means every non-structural count is 0; an empty scan is invalid; a `PASS` is contradicted by leftovers |
| claim `percentile` | nearest-rank percentile recomputed from samples; a percentile needs at least `100 / (100 - p) x minPercentileTailSamples` samples (p95 needs 20, p99 needs 100) or the claim fails with `PERCENTILE_SAMPLE_TOO_SMALL` |
| claim `check` and policy `requiredChecks` | a named check reported `PASS` needs usable evidence (and zero failures and at least one pass for test evidence); `NOT_RUN` is honest but a required check that was not run, or not reported, gives `INSUFFICIENT_EVIDENCE`; a failed required check fails the run |

## 6. Limits

- A profile is only as strong as the owner's process: nothing here stops the owner, or a process with the owner's permissions, from editing the profile and recomputing digests.
- Commands in the profile are descriptive; AH-05 does not run them and does not check that they exist.
- The Peephole profile is a **draft** written from observed evidence, not reviewed by the project owner; its paths and role scopes are provisional.
- Glob overlap detection is conservative and segment based; unusual glob syntax may be rejected or accepted too broadly.
