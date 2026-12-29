# AH-02 Implementation

**Status:** implemented and tested offline. Contract: [AH_02_CONTRACT.md](AH_02_CONTRACT.md). Test results and limits: [AH_02_VERIFICATION.md](AH_02_VERIFICATION.md). Depends on the AH-01 investigation (PR #7, commit `c9d3337`): this branch is based on it.

Python 3.11+ standard library only (no package manifest, no third-party code). No Claude Code or Codex execution, OTel change, API key, or paid call was made. Peephole, Cogic, existing skills, and the installer were not modified.

## Layout

| Path | Purpose |
| --- | --- |
| `tools/ah.py` | Launcher (`python tools/ah.py ...`); adds its own directory to `sys.path`, so it also works under `python -I` and from any directory |
| `tools/agent_harness/jsonutil.py` | Strict JSON: rejects NaN/Infinity, duplicate keys, huge exponents; floats parsed as `Decimal` |
| `tools/agent_harness/safepath.py` | Path validation and read-only, single-read evidence access |
| `tools/agent_harness/evidence.py` | Bundle/policy validation and the verifier |
| `tools/agent_harness/telemetry.py` | Claude/Codex normalization, price table, summary |
| `tools/agent_harness/cli.py` | `evidence verify`, `telemetry normalize`, `telemetry summarize` |
| `tests/python/` | 94 `unittest` tests, synthetic fixture builders, mutation check |
| `examples/ah02/` | Committed synthetic fixtures, golden outputs (`expected/`), `run_demo.py` |
| `.github/workflows/evidence-tools.yml` | New CI job: Ubuntu and Windows, Python 3.11 and 3.12 (additive; the installer workflow is untouched) |
| `.gitattributes` | New: `examples/ah02/** -text` so hashed fixtures are never line-ending converted (this checkout has `core.autocrlf=true`) |
| `.gitignore` | New: `__pycache__/`, `*.pyc` |

## Design decisions

- **Only exit 0 is success.** Verdicts: `VERIFIED` 0, `FAILED` 1, `INPUT_INVALID` 2, `INSUFFICIENT_EVIDENCE` 3, `INTERRUPTED` 4. Precedence `FAILED > INTERRUPTED > INSUFFICIENT_EVIDENCE > VERIFIED`. A PASS claim on an interrupted run is a contradiction, so it is `FAILED`.
- **Structured claims only.** Four claim types (`outcome`, `tests`, `measurement_summary`, `change`). Unknown fields are rejected so a typo cannot silently drop a check.
- **Recompute, never trust.** min/max/median and change percent are recomputed from raw samples in `Decimal` (precision 60). Percent is rounded `ROUND_HALF_UP` to `percentDecimals` (default 2) and compared with `percentTolerance` (default 0.01 pp); statistics use `valueTolerance` (default exact).
- **Baseline from another run is explicit.** Baseline evidence declares `role: baseline` and an `origin` (runId, commit); the file must match that origin. Current evidence must match the bundle. This is what catches reuse of a previous run's results as "current".
- **Single read.** Evidence bytes are read once (bounded), hashed, then parsed from the same bytes.
- **Verifier never writes evidence.** Files are opened read-only; `--output` inside the evidence root is refused (exit 2).
- **Telemetry honesty.** Every quantity is `{status, value, reason?}`; unmeasured data is `UNKNOWN`/`null` with a reason, never `0`. `billedCost` and `subscriptionUsage` are always `UNKNOWN` (not observable in CLI output). The host's `total_cost_usd` is stored as `hostReportedEstimate` and is never merged with `listPriceEstimate`. `executionMode`, `runId`, and `agentRole` are caller-declared (the `status` field on `runId`/`agentRole` means "supplied", not "observed").
- **No built-in prices.** Prices come only from a versioned table with `source`, `effectiveFrom`, and a `synthetic` flag. The shipped example table is invented test data.

## CLI

Run from the repository root (any directory works). `--report json` produces machine-readable output; `text` (default) is a human summary. Exit codes: see above; telemetry commands use `0` success, `2` input error, `3` incomplete source with `--strict`.

```text
python tools/ah.py evidence verify BUNDLE [--evidence-root DIR] [--policy FILE]
                                          [--expect-run-id ID] [--expect-commit SHA]
                                          [--report text|json] [--output FILE]
python tools/ah.py telemetry normalize --input FILE [--source-format auto|claude-json|codex-jsonl]
                                       [--price-table FILE] [--observed-at YYYY-MM-DD]
                                       [--run-id ID] [--agent-role ROLE]
                                       [--execution-mode subscription-cli|api-key-cli|unknown]
                                       [--codex-usage incremental|cumulative] [--strict]
                                       [--report text|json] [--output FILE]
python tools/ah.py telemetry summarize RECORD.json [RECORD.json ...] [--report text|json] [--output FILE]
```

`--evidence-root` defaults to the bundle's directory. Supplying `--expect-run-id` and `--expect-commit` from a source independent of the bundle is what anchors identity (see trust model in the contract).

### Real session from this implementation

```text
$ python tools/ah.py evidence verify examples/ah02/false-success/bundle.json --expect-run-id run-0002 --expect-commit 0123456789abcdef0123456789abcdef01234567
Evidence verification: FAILED (exit 1)
  run run-0002 | task task-demo | project demo-project | commit 0123456789ab
  [FAIL] OUTCOME_CONTRADICTED claim.0.outcome: PASS claimed but evidence 'tests' records 1 failed test(s)
  checks: 15 passed, 1 not passed
  recomputed change: 20% (request_latency, baseline median 100 -> candidate median 80)

$ python tools/ah.py evidence verify examples/ah02/inflated-improvement/bundle.json --expect-run-id run-0002 --expect-commit 0123456789abcdef0123456789abcdef01234567
Evidence verification: FAILED (exit 1)
  [FAIL] CHANGE_MISMATCH claim.3.change: claimed change differs from recomputed change (positive = improvement)
      expected=35 actual=20
  checks: 15 passed, 1 not passed

$ python tools/ah.py telemetry normalize --input examples/ah02/telemetry/codex-turn.jsonl --execution-mode subscription-cli
Telemetry record: openai/codex-cli, subscription-cli, completeness COMPLETE, scope single_turn
  model: UNKNOWN (NOT_REPORTED_BY_SOURCE)
  inputTokens          315 [DERIVED]
  cachedInputTokens    24448 [MEASURED]
  cacheWriteTokens     UNKNOWN (NOT_REPORTED_BY_SOURCE)
  outputTokens         122 [MEASURED]
  reasoningTokens      0 [MEASURED]
  totalInputTokens     24763 [MEASURED]
  durationMs           UNKNOWN (NOT_REPORTED_BY_SOURCE)
  billedCost           UNKNOWN (NOT_OBSERVABLE_FROM_CLI_OUTPUT)
  listPriceEstimate    UNKNOWN (NO_PRICE_TABLE)
  hostReportedEstimate UNKNOWN (NOT_REPORTED_BY_SOURCE)
  subscriptionUsage    UNKNOWN (NOT_OBSERVABLE_FROM_CLI_OUTPUT)
  warning: CODEX_INPUT_INCLUDES_CACHED_IS_INFERRED
```

`python examples/ah02/run_demo.py` replays all seven demo flows (verified report, false success blocked, inflated improvement blocked, tampered evidence detected, Claude and Codex normalization, `UNKNOWN` for missing cost data, and a cost summary) and prints them.

## Telemetry source formats (documented, synthetic fixtures)

| Source | Fields used | Notes |
| --- | --- | --- |
| Claude Code `claude -p --output-format json` / `stream-json` | `type: result`, `total_cost_usd`, `usage.{input_tokens, output_tokens, cache_read_input_tokens, cache_creation_input_tokens}`, `modelUsage.<model>.{inputTokens, outputTokens, cacheReadInputTokens, cacheCreationInputTokens}`, `duration_ms`, `num_turns`, `is_error` | `modelUsage` and `total_cost_usd` are running totals: the last result wins (cost uses the maximum so a trailing zero cannot erase it). `usage` is per turn and main loop only: used, summed, only when `modelUsage` is absent (scope `main_loop_only`). Input tokens exclude cache (documented) |
| Codex `codex exec --json` | `thread.started`, `turn.started`, `turn.completed.usage.{input_tokens, cached_input_tokens, output_tokens, reasoning_output_tokens}`, `turn.failed`, `error` | `input_tokens` is *inferred* to include cached tokens; uncached = input - cached. Multiple turns are assumed incremental unless `--codex-usage cumulative`. No model, duration, or cost is in these events |

Field names come from the official Claude Code and OpenAI Codex documentation pages read on 2026-12-29. **No real Claude Code or Codex output was captured or used**; compatibility with real output is unverified (see verification document).

## Not implemented / future

- Free-text report parsing; DB, dashboard, or external runtime (by design).
- Declaring a Codex model so a price estimate is possible (today: `UNKNOWN`, `MODEL_UNKNOWN`/`NO_PRICE_TABLE`).
- Signing/attestation of evidence; run-controller integration that supplies `--expect-*` values (AH-04).
- Project profiles (Peephole, Cogic): the contract keeps common schemas here; project-specific policy files and thresholds are meant to live with each project and be passed via `--policy` (AH-05/06).
- License: the repository still has **no `LICENSE`**. MIT is a candidate; `docs/SOURCES.md` records concept-only adaptation with no third-party code or text copied, and the AH-02 code is original, so nothing seen blocks MIT. The decision is the owner's and is not made here.
