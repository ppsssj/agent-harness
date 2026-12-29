# AH-02 Implementation Contract

**Status:** written and committed before implementation. Defines inputs, outputs, success and failure conditions for the evidence verifier and the telemetry normalizer. Context: [AH_01_ARCHITECTURE_PROPOSAL.md](AH_01_ARCHITECTURE_PROPOSAL.md) sections 3, 6, 8. Implementation details and test results are recorded later in `AH_02_IMPLEMENTATION.md` and `AH_02_VERIFICATION.md`.

Language: Python 3.11+ standard library only (observed locally: 3.11.9 on Windows, 3.12.3 in WSL Ubuntu 24.04). No third-party packages.

## 1. Principles

1. Only exit code `0` from `evidence verify` means `VERIFIED`. Every other outcome, including malformed input, is non-zero.
2. Missing required information is never success.
3. The verifier recomputes; it does not trust reported numbers. It never modifies evidence.
4. Unmeasured data is `UNKNOWN`, never `0`.
5. Structured claims only. Free-text reports are not parsed in this MVP; a human-readable report can later be generated *from* a verified bundle.

## 2. Evidence bundle (`ah.evidence.v1`)

A JSON object submitted by whoever ran the task. Unknown keys are rejected so typos cannot silently drop a check.

| Field | Type | Rule |
| --- | --- | --- |
| `schemaVersion` | string | exactly `ah.evidence.v1` |
| `runId`, `taskId`, `projectId` | string | `[A-Za-z0-9._:-]{1,128}` |
| `commitSha` | string | 40 or 64 lowercase hex |
| `run.status` | string | `COMPLETED` or `INTERRUPTED` |
| `run.exitCode` | integer or null | required key; `null` is only meaningful for `INTERRUPTED` |
| `run.startedAt`, `run.finishedAt` | string | ISO-8601 with offset or `Z`; `finishedAt >= startedAt` |
| `evidence[]` | array | entries below |
| `claims[]` | array | structured claims below |

Evidence entry: `id`, `kind` (`test-results` \| `measurements` \| `log` \| `other`), `path` (relative, POSIX or Windows separators accepted), `sha256` (lowercase hex), optional `role` (`current` default, or `baseline`), and for `role: baseline` an `origin` object `{runId, commitSha}`.

### Evidence file contents

- `ah.test-results.v1`: `schemaVersion`, `runId`, `commitSha`, `passed`, `failed`, `skipped` (non-negative integers), optional `total` (must equal the sum).
- `ah.measurements.v1`: `schemaVersion`, `runId`, `commitSha`, `metric`, `unit`, `direction` (`lower_is_better` \| `higher_is_better`), `samples` (finite numbers, at least `minSamples`).

Identity inside each file must equal the bundle (`role: current`) or the entry's `origin` (`role: baseline`).

### Claims

| `type` | Fields | What the verifier checks |
| --- | --- | --- |
| `outcome` | `status` = `PASS` or `FAIL` | A `PASS` claim requires `run.status = COMPLETED`, `exitCode = 0`, and every referenced test evidence with `failed = 0`. `FAIL` claims are conservative and not contradiction-checked |
| `tests` | `evidenceId`, `passed`, `failed`, `skipped` | Counts equal the evidence file's counts |
| `measurement_summary` | `evidenceId`, `min`, `max`, `median` | Recomputed from `samples`; compared with `valueTolerance` |
| `change` | `baselineEvidenceId`, `candidateEvidenceId`, `claimedChangePercent` | Recomputed from medians (positive = improvement, negative = regression); compared with `percentTolerance` |

Change formula: `lower_is_better`: `(baseline - candidate) / baseline * 100`; `higher_is_better`: `(candidate - baseline) / baseline * 100`. Baseline median `<= 0` is undefined and fails with `BASELINE_ZERO_OR_NEGATIVE`. Metric, unit, and direction must match between baseline and candidate.

## 3. Policy (`ah.policy.v1`, optional file; defaults shown)

| Field | Default | Meaning |
| --- | --- | --- |
| `requiredClaims` | `["outcome"]` | claim types that must be present, else `INSUFFICIENT_EVIDENCE` |
| `requiredEvidenceKinds` | `[]` | evidence kinds that must be present |
| `passRequiresEvidenceKinds` | `["test-results"]` | a `PASS` outcome claim needs usable current evidence of each kind, else `INSUFFICIENT_EVIDENCE` (added by the AH-03 follow-up for review finding F1; set `[]` to opt out explicitly) |
| `passRequiresMinPassedTests` | `1` | a `PASS` claim needs at least this many `passed` tests summed over current `test-results` evidence; empty or all-skipped results give `INSUFFICIENT_EVIDENCE` / `NO_PASSING_TESTS` (review finding F3) |
| `minSamples` | `3` | minimum samples per measurement evidence |
| `percentDecimals` | `2` | recomputed percent is rounded `ROUND_HALF_UP` to this many places |
| `percentTolerance` | `"0.01"` | allowed absolute difference (percentage points) after rounding |
| `valueTolerance` | `"0"` | allowed absolute difference for min/max/median |
| `maxEvidenceBytes` | `16777216` | per-file read limit |
| `allowDuplicateContent` | `false` | identical SHA-256 under different ids fails |
| `requireExpectedIdentity` | `false` | if true, `--expect-run-id` and `--expect-commit` must be supplied |

Arithmetic uses `decimal.Decimal`; JSON numbers are parsed as Decimal, never binary floats.

## 4. Verdicts and exit codes

| Status | Meaning | Exit |
| --- | --- | --- |
| `VERIFIED` | every applicable check passed | `0` |
| `FAILED` | at least one check contradicted the bundle or evidence was tampered/unsafe | `1` |
| `INPUT_INVALID` | bundle/policy unparseable or structurally invalid; no verdict possible | `2` |
| `INSUFFICIENT_EVIDENCE` | required evidence, claim, or exit code is missing; nothing contradicted | `3` |
| `INTERRUPTED` | `run.status = INTERRUPTED` and nothing contradicted | `4` |

Precedence when several apply: `FAILED` > `INTERRUPTED` > `INSUFFICIENT_EVIDENCE` > `VERIFIED`. Usage errors (bad CLI arguments, unreadable bundle file) also exit `2`.

## 5. Failure conditions the verifier must produce

`HASH_MISMATCH`, `EVIDENCE_FILE_MISSING` (insufficient), `PATH_NOT_ALLOWED` (absolute, drive, UNC, `..`, reserved names, symlink or Windows reparse point at any component, escape from root), `EVIDENCE_TOO_LARGE`, `EVIDENCE_CONTENT_INVALID` (bad JSON, NaN/Infinity, wrong types, negative counts), `RUN_ID_MISMATCH`, `COMMIT_MISMATCH`, `EXPECTED_RUN_ID_MISMATCH`, `EXPECTED_COMMIT_MISMATCH`, `DUPLICATE_EVIDENCE_ID`, `DUPLICATE_EVIDENCE_PATH`, `DUPLICATE_EVIDENCE_CONTENT`, `TEST_COUNT_MISMATCH`, `OUTCOME_CONTRADICTED`, `STAT_MISMATCH`, `CHANGE_MISMATCH`, `BASELINE_ZERO_OR_NEGATIVE`, `METRIC_MISMATCH`, `TOO_FEW_SAMPLES`, `TIME_ORDER_INVALID`, `REQUIRED_CLAIM_MISSING`, `REQUIRED_EVIDENCE_KIND_MISSING`, `DANGLING_EVIDENCE_REF`, `EXIT_CODE_MISSING`, `RUN_INTERRUPTED`, plus (added during implementation) `EVIDENCE_NOT_REGULAR_FILE`, `EVIDENCE_KIND_MISMATCH`, `EVIDENCE_UNUSABLE` (a claim relies on evidence that already failed integrity or content checks).

## 6. Verification result (`ah.verification-result.v1`)

`status`, `exitCode`, identity fields, `verifierVersion`, `policy` (effective), `checks[]` (`id`, `status` = `PASS`/`FAIL`/`INSUFFICIENT`/`INTERRUPTED`/`SKIPPED`, `code`, `message`, optional `expected`/`actual`), `failureReasons[]` (codes of non-passing checks), `recomputed` (stats and change values as decimal strings), `warnings[]`. Numbers are emitted as strings to avoid float round-trip.

## 7. Evidence path safety

Evidence is read only from beneath a single operator-supplied root. Each path component is `lstat`ed from the root: any symlink or Windows reparse point (including junctions) is refused; the final component must be a regular file; the real path must stay under the real root. The file is read once into memory (bounded), then hashed and parsed from the same bytes, so a file swapped between hash and parse cannot pass. The verifier opens evidence read-only and refuses to write `--output` inside the evidence root.

## 8. Trust model and limits

- Matching `runId`/`commitSha` between a bundle and its evidence proves internal consistency, **not** authenticity. A producer who fabricates raw data, hashes, and identity consistently will pass.
- Out-of-band anchors reduce this: the caller (a future run controller, not the agent being checked) supplies `--expect-run-id` and `--expect-commit`; without them the identity check is reported `SKIPPED` with a warning.
- **The policy is part of the trust boundary.** The verifier applies whatever policy it is given; an agent that can choose the policy file can weaken it (`passRequiresEvidenceKinds: []`, `passRequiresMinPassedTests: 0`, larger tolerances, fewer `requiredClaims`) and turn a failure into a pass. Mitigation, not prevention: the result carries `policyDigest` (SHA-256 of the canonical effective policy) so a controller that owns the policy can compare it with the digest it expects; the policy must come from the project/controller, never from the party being verified.
- Not covered: signing, attestation, time-of-collection proof, evidence produced by the verified party's own tooling, correctness of the tests themselves, free-text report content, hardlinks, alternate data streams, or race conditions after the single read.
- A `VERIFIED` result means: *given these files, the structured claims are consistent with them under this policy.*

## 9. Telemetry record (`ah.telemetry.v1`)

Every measured quantity is an object `{status, value, reason?}` with `status` in `MEASURED` (read from the source), `DERIVED` (computed by the normalizer), `UNKNOWN` (not available; `value` is `null`, `reason` says why), or `NOT_APPLICABLE`. `UNKNOWN` is never serialized as `0`; a real zero is `{status: MEASURED, value: 0}`.

Fields: `schemaVersion`, `recordId`, `provider`, `host`, `model` (+ `models[]`), `executionMode` (`subscription-cli` \| `api-key-cli` \| `unknown`, declared by the caller; the sources do not say), `runId`, `agentRole`, `usageScope` (`whole_tree` \| `main_loop_only` \| `single_turn` \| `unknown`), `accumulation`, `completeness` (`COMPLETE` \| `INCOMPLETE`), `inputTokens` (uncached), `outputTokens`, `cachedInputTokens`, `cacheWriteTokens`, `reasoningTokens`, `totalInputTokens` (derived, no double count), `requestCount`, `retryCount`, `durationMs`, `billedCost`, `listPriceEstimate`, `hostReportedEstimate`, `subscriptionUsage`, `source` (`format`, `sha256`, event count), `warnings[]`.

Rules:
1. `billedCost` and `subscriptionUsage` are `UNKNOWN` (`NOT_OBSERVABLE_FROM_CLI_OUTPUT`) for both hosts; they are never inferred. The host-reported `total_cost_usd` is a client-side estimate (official docs) and lives in `hostReportedEstimate`.
2. `listPriceEstimate` is computed only from a price table with `source` and `effectiveFrom`, for a known model, with every needed token class known; otherwise it is `UNKNOWN` with a reason. It never falls back to the host-reported estimate (that stays in `hostReportedEstimate`), so the two are never presented as one number. No prices are built into the code.
3. `inputTokens` always means uncached input. Claude Code reports uncached input already (documented). Codex's `input_tokens` is treated as including `cached_input_tokens` (**inferred** from the official example where cached <= input; not stated in the pages read), so uncached = input - cached; if cached > input the field is `UNKNOWN` (`SEMANTICS_CONTRADICTED`).
4. Claude `modelUsage` and `total_cost_usd` are running totals: the last result event wins, they are never summed across events. `usage` is per turn and main-loop only: used (summed) only when `modelUsage` is absent, with scope `main_loop_only`.
5. Codex `turn.completed.usage` is assumed incremental per turn and summed (`--codex-usage cumulative` switches to last-wins). The assumption is recorded in `accumulation`.
6. Events with an explicit `uuid`/`id`/`event_id` that repeat in one input are counted once. Identical events without ids cannot be distinguished from legitimate repeats; `telemetry summarize` instead rejects the same source twice via `recordId` (hash of format + source bytes).
7. A truncated final line or a log without a terminal usage event yields `completeness: INCOMPLETE` with token fields `UNKNOWN`.
8. `summarize` never mixes: execution modes, providers, currencies, price tables/versions, or cost kinds. Token sums over partly unknown records are labeled `PARTIAL` with `known`/`total` counts.

## 10. Price table (`ah.price-table.v1`)

`id`, `version`, `currency`, `source` (URL), `effectiveFrom` (date), optional `effectiveTo`, `unit` = `per_million_tokens`, `synthetic` (boolean; test tables set `true`), `models`: `{modelId: {input, output, cacheRead?, cacheWrite?, reasoningBilledAs?}}` with decimal strings. A token class whose price is explicitly `null` is not billed for that model and is ignored. A class with no price key is *unspecified*: it is acceptable only if its measured count is `0`, otherwise the estimate is `UNKNOWN`. A priced class whose token count is `UNKNOWN` makes the estimate `UNKNOWN`. Reasoning tokens > 0 require `reasoningBilledAs: "included_in_output"` or the estimate is `UNKNOWN`.

## 11. Out of scope

Free-text report parsing, databases, dashboards, external runtimes, real Claude Code/Codex execution, OTel configuration, API keys, any project-specific profile (Peephole/Cogic), license selection. Fixtures are synthetic and follow the *documented* formats; real-output compatibility is not claimed.
