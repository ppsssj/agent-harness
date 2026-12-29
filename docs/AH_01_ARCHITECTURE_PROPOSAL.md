# AH-01 Architecture Proposal

**Status:** design only. Nothing here is implemented. Evidence behind the choices is in [AH_01_CURRENT_STATE.md](AH_01_CURRENT_STATE.md) and [AH_01_OPEN_SOURCE_COMPARISON.md](AH_01_OPEN_SOURCE_COMPARISON.md); measurement design is in [AH_01_EVALUATION_PLAN.md](AH_01_EVALUATION_PLAN.md).

Labels: **FACT**, **INFERENCE**, **ASSUMPTION**, **DECISION**, **UNKNOWN**.

## 1. Goal and non-goals

Goal: automate the loop *plan -> implement -> independent review -> deterministic verification -> evidence report -> PR*, reusable across projects (Peephole, Cogic as first users) and across hosts (Claude Code, Codex), with the smallest set of new parts.

Non-goals: a general agent framework, a hosted service, a model-specific system, API-key based execution, or touching any target project in this phase.

## 2. Strategy options

| | A. Lightweight | B. Toolkit extension | C. Programmable orchestration | D. Hybrid |
| --- | --- | --- | --- | --- |
| Idea | Keep repo; add skills, subagent definitions, hooks, scripts | Layer Superpowers/Spec Kit on top | LangGraph or an SDK runs everything | Policy + skills + verifiers stay here; a thin run-state layer and host adapters; external runtime only when a trigger fires |
| Initial cost | Low | Medium (two process models to reconcile) | High | Low to medium |
| Running cost | Host usage only | Host usage; more context from extra skills (**INFERENCE**) | API keys likely (SDK path) | Host usage only by default |
| New dependencies | None | Plugin(s) and/or Python 3.11 + uv | Python stack, checkpointer, keys | None initially (PowerShell/Python stdlib TBD in AH-02) |
| Maintainability | High (small) | Medium (tracks upstream changes in two projects) | Medium to low | High, if the interface stays narrow |
| Scalability | Weak: no state/resume/parallel safety | Medium | High | Medium now, can grow |
| Provider lock-in | None | None | Depends | None |
| Fit for Windows + subscription CLIs | Good | Good | Poor (keys, packaging) | Good |
| Meets the safety list (resume, no double run, bounded retries) | No | Partly (Spec Kit state) | Yes | Yes, in a small custom form |

**DECISION: Option D (Hybrid), staged.** A is the starting point and D is A plus two small additions: a file-based run ledger and host adapters. Option C is not rejected permanently; adopt it only if **any** of these triggers is observed in AH-04/AH-05 evidence: (1) the file ledger cannot give safe concurrent resume across more than one working tree, (2) a project needs a graph with more than ~10 conditional nodes, (3) the user approves API-key execution for unattended CI.

## 3. Layering

| Layer | Responsibility | Lives in | Status |
| --- | --- | --- | --- |
| L1 Engineering policy | Contract, evidence rules, approval classes, invariants | `AGENTS.md`, `policy/` | exists (prose) / extend |
| L2 Skills | Judgment procedures | `skills/` | exists |
| L3 Project profiles | Per-project commands, thresholds, evidence paths, forbidden actions, budgets | `profiles/<project>.yaml` kept in this repo as examples; real profile lives with the project or in a user-owned location | new |
| L4 Agent roles | planner, implementer, reviewer, verifier-reporter, as role definitions with allowed tools and context lists | `agents/` | new |
| L5 Run state | Run ledger, locks, approvals, retries, checkpoints | `runs/<run-id>/` (git-ignored, outside target repos) | new |
| L6 Deterministic verifiers | Statistics, hash comparison, exit-code capture, report-vs-raw-data check, resource sweeps | `verifiers/` (small scripts, no LLM) | new |
| L7 Host adapters | Translate a "task" into `claude -p` or `codex exec` calls, capture JSON output and usage | `adapters/` | new |
| L8 Evidence and schemas | JSON Schemas for result, evidence manifest, telemetry | `schemas/` | new |
| L9 Evaluation | Scenarios, negative controls, scoring, cost analysis | `evals/` | extend |
| L10 Cost monitor | Collect, normalize, budget-check telemetry | `telemetry/` | new |

### Who decides what

| AI judgment (LLM) | Deterministic program (never LLM) |
| --- | --- |
| Decompose a task, propose a plan | Mean/median/percentile of measurements |
| Write or modify code | Hash comparison of artifacts |
| Review for design/security smell | Process exit codes, test result parsing |
| Explain a result in prose | Compare every number in a report against raw data |
| Choose which skill applies | Check that required evidence files exist and hash-match |
| Classify an anomaly as noise or a defect, **as a proposal** | Final PASS/FAIL/NOT_RUN status |

**DECISION:** an LLM can never set a status to `PASS`. Status is computed by the verifier from exit codes and evidence; the model may only attach commentary. Missing evidence yields `NOT_RUN`, never an inferred pass.

## 4. Target directory structure

```text
agent-harness/
  AGENTS.md  CLAUDE.md                # unchanged contract and adapter
  skills/                             # existing 9 + later: verification-evidence, review
  agents/                             # role definitions (planner, implementer, reviewer, reporter)
  policy/
    approval-gates.md                 # action classes and who may approve
    safety-limits.md                  # default caps: retries, wall time, turns, budget
  profiles/
    _schema.md
    peephole.example.yaml
    cogic.example.yaml
  schemas/
    run-ledger.schema.json
    verifier-result.schema.json
    evidence-manifest.schema.json
    telemetry-event.schema.json
  verifiers/                          # deterministic, language chosen in AH-02
    stats / hash-compare / report-vs-raw / exit-code / resource-sweep
  adapters/
    claude/  codex/                   # headless invocation + output normalization
  telemetry/
    collector / normalizer / budget-check
  evals/                              # scenarios, fixtures, scoring
  runs/                               # git-ignored runtime state (never committed)
  scripts/ docs/ templates/ references/ tests/   # existing, unchanged
```

Existing installer, skills, tests, and `main` are preserved; new directories are additive.

## 5. Architecture diagram

```mermaid
flowchart TB
  U[User] -->|goal + approvals| ORCH
  subgraph Policy["L1-L3 Policy, skills, profiles"]
    P1[AGENTS.md / policy]
    P2[skills]
    P3[project profile]
  end
  Policy --> ORCH[Run controller - small, deterministic]
  ORCH <--> LED[(Run ledger and locks - runs/ID)]
  ORCH --> ROLES[L4 role definitions]
  ROLES --> AD[L7 host adapters]
  AD -->|claude -p / codex exec| HOST[(User's own Claude Code / Codex login)]
  AD --> TEL[L10 telemetry collector]
  ORCH --> VER[L6 deterministic verifiers]
  VER --> EVD[(Evidence store + hashes)]
  EVD --> REP[Report generator - numbers from evidence only]
  TEL --> MON[Cost monitor and budget guard]
  MON --> ORCH
  ORCH -->|gate request| U
  REP --> PR[Draft PR - only after approval]
```

The **run controller** is the only new moving part with logic: a short script (not an agent) that reads the ledger, decides the next step from the plan and profile, enforces limits, invokes an adapter or verifier, and records the result. Agents never decide whether a step runs twice or whether a gate may be skipped.

## 6. Safety conditions mapped to mechanisms

| Requirement | Mechanism |
| --- | --- |
| No duplicate execution of one task | Idempotency key = hash(task id + input hashes + profile version); controller refuses a second `RUNNING` ledger entry; a completed step with unchanged key is replayed from ledger, not re-run (same idea as Spec Kit replay) |
| Parallel file conflicts | One git worktree per implementer; each task declares a path allowlist; controller rejects overlapping allowlists in parallel groups; merge order serialized by controller |
| Unbounded loops | Hard caps per step: attempts (default 2), turns (`--max-turns`), wall time, and budget; breaching a cap sets `BLOCKED`, never "retry once more" |
| Retry and time limits | Retry budget stored in ledger and decremented by the controller; a retry needs a changed input (new diff or new evidence), otherwise it is refused |
| Resume after interruption | Ledger is append-only JSON Lines, written before and after each step; on restart the controller finds steps with `STARTED` without `FINISHED`, marks them `INTERRUPTED`, and requires an explicit decision (re-run vs. discard) when the step had side effects |
| Credential exposure | Adapters pass a minimal environment allowlist; no keys in profiles or ledger; secret-pattern scan of evidence and report before any push; telemetry never stores prompts (Claude Code `OTEL_LOG_USER_PROMPTS` stays off, FACT: default disabled) |
| Untrusted content | Fetched pages, repo files, and tool output are data; reviewer and verifier roles get no write tools and no network by default; `claude -p` is run with `--bare` only where an API key is approved, otherwise from a trusted checkout only (FACT: non-bare `claude -p` loads project hooks and MCP servers without a trust prompt) |
| No false PASS | Verifier computes status; report generator refuses numbers absent from evidence; negative controls in the evaluation plan |
| Approval gates | See table below; gate requests are ledger entries that block until a human verdict is recorded |
| Reuse of prior results | Evidence carries run ID, input hashes, and timestamps; verifier rejects evidence whose input hash does not match the current tree |

### Approval classes

| Class | Examples | Rule |
| --- | --- | --- |
| G0 | Read, analyze, edit in own worktree, run profile-listed tests | No approval |
| G1 | Run a long or resource-heavy benchmark, install a dependency, use network beyond allowlist | Approval once per run, recorded |
| G2 | Privilege elevation, system configuration change, global install, delete outside worktree, API-key or paid usage | Per-action explicit approval |
| G3 | Push, open Draft PR | Explicit approval; Draft only |
| G4 | Merge to `main`, release, deployment | Never automated in this roadmap; human performs it |

## 7. Project profiles: common vs project-specific

| Concern | Common (this repo) | Peephole profile | Cogic profile |
| --- | --- | --- | --- |
| Run loop, ledger, gates, caps | Yes | | |
| Statistics, hash, report-vs-raw verifiers | Yes | supplies metric names and tolerances | supplies artifact lists |
| Baseline measurement | generic "N runs, discard warm-up, report median/spread" | rootfs allocation, sandbox isolation, PostgreSQL integration, host CPU/memory/disk watch, leftover-resource sweep, evidence hash | render performance, cache measurement |
| Correctness checks | | isolation checks | AST relationship and artifact hash comparison, analysis accuracy |
| UI / release | | | UI regression, VS Code extension release checks |
| Forbidden actions | default list | project list (e.g. no host-level changes) | project list |
| Heavy test commands | none | listed with G1 gate | listed with G1 gate |

**Application scenarios (design only; no project was opened or run):**

*Peephole.* Baseline measurement -> verifier computes median/spread from raw files -> a candidate change (rootfs allocation) in an isolated worktree -> same measurement -> verifier compares against baseline with the profile's tolerance -> sandbox isolation and PostgreSQL integration run as G1 steps -> a resource sweep verifies no leftover processes/files -> evidence hashes recorded -> report generated only from evidence -> reviewer role (read-only) checks the report's numbers against raw data -> G3 gate -> Draft PR.

*Cogic.* Analysis accuracy and AST/artifact hash comparison are verifier outputs; rendering and cache changes use the same baseline-vs-candidate flow; UI regression and the VS Code extension release checks are listed commands in the profile; research evidence stays as hashed files in the evidence store.

## 8. AI Cost Engineering and token telemetry

### 8.1 What the hosts expose (observed 2026-12-29)

| Source | Data available | How to collect | Billing meaning |
| --- | --- | --- | --- |
| Claude Code `claude -p --output-format json` | `total_cost_usd`, per-model cost, `session_id`, usage; documented as a **client-side estimate** | Parse stdout in the adapter | Estimate of API list price; on subscriptions it is **not the bill** (FACT, `costs`) |
| Claude Code OpenTelemetry | Metrics `claude_code.token.usage` (by type, model, `skill.name`, `agent.name`), `claude_code.cost.usage`, `claude_code.active_time.total`; event `claude_code.api_request` with `input_tokens`, `cache_read_tokens`, `cache_creation_tokens`, `duration_ms` | `CLAUDE_CODE_ENABLE_TELEMETRY=1` and an exporter; `console` exporter works without any backend | Same estimate semantics; set in user/managed environment because exporter variables in project settings are ignored (FACT) |
| Claude Code `/usage` | Session token usage, plan-limit bars | Interactive only | Plan consumption view, not a charge |
| Codex `codex exec --json` | JSONL events; `turn.completed` carries `usage` with `input_tokens` and `cached_input_tokens` | Parse stdout in the adapter | Token counts; billing depends on ChatGPT plan vs API key (**UNKNOWN** for plan accounting) |
| OpenAI Agents SDK | `usage.request_usage_entries`; failed attempts without usage report zero though true count unknown | SDK | API billing; shows the zero-vs-unknown trap |
| LangGraph / Agent Framework | Model-call usage via the model wrapper; Agent Framework has built-in OpenTelemetry | Library callbacks / OTel | API billing if keys used |
| Superpowers / Spec Kit | None found | n/a | n/a |

Anything not listed or not read (for example Codex session log files on disk, or plan-limit accounting for headless runs) is **UNKNOWN**.

### 8.2 Three separate cost columns (never merged)

| Column | Meaning | Source | Absent value |
| --- | --- | --- | --- |
| `billed_cost` | Actual invoice or credit deduction | Provider invoice/console | `UNKNOWN` unless the user supplies it |
| `list_price_estimate` | tokens x public unit price for the model, price table version recorded | Computed by monitor | `UNKNOWN` if tokens or price entry missing |
| `subscription_usage` | Share of plan limits consumed | `/usage` snapshot taken by the user, or provider UI | `UNKNOWN` by default |

Rules: no field defaults to `0`; `0` is valid only when the measurement source says zero. Each value carries `source` and `quality` (`MEASURED`, `ESTIMATED`, `UNKNOWN`). A run on a subscription has `billed_cost = UNKNOWN` (no API charge is observable), `list_price_estimate` computed, and `subscription_usage` from optional snapshots.

### 8.3 Common telemetry schema (proposal)

One JSON object per model call, plus one per step and per run (JSON Lines).

```json
{
  "schema": "ah.telemetry.v1",
  "run_id": "…", "step_id": "…", "task_id": "…", "attempt": 1,
  "agent_role": "implementer", "skill": "implementation",
  "host": "claude-code|codex|other", "host_version": "UNKNOWN|x.y.z",
  "model": "UNKNOWN|id", "routing_reason": "default|cheap-tier|escalation",
  "started_at": "…", "wall_ms": {"value": 1234, "quality": "MEASURED"},
  "tokens": {
    "input": {"value": null, "quality": "UNKNOWN"},
    "output": {"value": null, "quality": "UNKNOWN"},
    "cache_read": {"value": null, "quality": "UNKNOWN"},
    "cache_write": {"value": null, "quality": "UNKNOWN"}
  },
  "calls": 1,
  "context_loaded": [{"path": "skills/verification/SKILL.md", "bytes": 1234, "sha256": "…"}],
  "cost": {
    "billed": {"value": null, "quality": "UNKNOWN", "currency": "USD"},
    "list_price_estimate": {"value": null, "quality": "UNKNOWN", "price_table": "id@date"},
    "subscription_usage": {"value": null, "quality": "UNKNOWN"}
  },
  "outcome": "SUCCESS|FAIL|BLOCKED|INTERRUPTED",
  "retry_of": null,
  "source": "claude -p json | otel | codex exec --json | manual"
}
```

Aggregates required by evaluation: tokens per **verified-successful** task, calls per success, retries per success, wasted tokens (attempts that ended `FAIL`/`INTERRUPTED`), wall time, and fraction of fields `UNKNOWN`.

### 8.4 Cost Monitor

```mermaid
flowchart LR
  A1[claude adapter - JSON result] --> N
  A2[codex adapter - JSONL events] --> N
  A3[optional OTel console/OTLP] --> N
  N[Normalizer - maps to ah.telemetry.v1, UNKNOWN when absent] --> S[(telemetry.jsonl per run)]
  S --> B[Budget guard]
  S --> R[Cost report - three columns, per success]
  PT[(Price table, versioned)] --> R
  B -->|cap reached| C[Run controller: BLOCKED + gate request]
```

Budget guard behavior: caps are expressed in tokens, calls, wall time, and (when computable) list-price estimate. A cap on an `UNKNOWN` quantity is not silently passed: the guard falls back to calls/wall-time caps and records that the token cap could not be enforced. Native flags (`--max-turns`, `--max-budget-usd`) are used as a second line of defense.

### 8.5 Feasibility of cost-reduction techniques

| Technique | What it means here | Feasibility | Evidence / constraint |
| --- | --- | --- | --- |
| Selective context loading | Each role gets an explicit file list; skills expose short descriptions and load bodies on demand | **High** | Skills already use progressive disclosure; `context_loaded` telemetry measures it; `--bare` skips auto-discovery but needs API key (FACT) so on a subscription use role-specific prompts and trimmed instruction files instead |
| Context caching | Keep a stable prefix so the provider's prompt cache hits | **Medium, mostly host-controlled** | Claude Code reports `cache_read_tokens` / `cache_creation_tokens` and documents cache lifetime; we can only keep prefixes stable and avoid editing the system/instruction prefix mid-session; explicit cache control needs API access (not approved) |
| Model routing | Cheaper model for mechanical steps, stronger for planning/review | **Medium** | Both CLIs accept a model option (Claude Code CLI documents `--model`; Codex equivalent not verified: **UNKNOWN**); benefit only measurable once telemetry exists; quality risk must be gated by the same verifiers |
| Conditional agent execution | Run an agent only if a deterministic precheck shows it is needed (e.g., skip review agent when the diff is docs-only; skip implementer when verifier already passes) | **High** | Pure controller logic; the largest expected saving because the zero-token path is a script |
| Retry budget | Per-step and per-run caps; retry only with changed input | **High** | Controller-level; the SDK/CLI flags provide backstops |
| Checkpoint resume | Re-run only unfinished steps, replay finished ones from the ledger | **High** | Spec Kit shows the pattern; file ledger is sufficient; cannot resume a *model's* in-flight context except via `--resume` of a session (FACT, Claude Code) |

All six are **feasibility assessments from documentation**, not measured savings. No saving percentage is claimed.

### 8.6 What can be verified without API keys or paid calls
- Schema validity, normalizer behavior, price-table arithmetic, and budget-guard logic using **recorded or synthetic fixtures**, including malformed and missing-field fixtures that must produce `UNKNOWN`.
- Static context footprint of each role (bytes and hash of loaded files; token counts are estimates with a stated method, never exact).
- Controller behavior (locks, resume, caps, gates) with a fake adapter.
- **Not verifiable without running a model:** real token counts, cache hit rates, quality-adjusted cost. Running `claude -p`/`codex exec` under the user's own login consumes subscription allowance (not an API charge, to the extent documented); that pilot needs the user's explicit approval (a G1 action) and is deferred to AH-07.

## 9. Open decisions for the owner
1. Add a `LICENSE` (none today) and choose terms.
2. Implementation language for verifiers/controller (PowerShell is native to the installer; Python stdlib is more portable; Node is not currently present). Decide in AH-02.
3. Where real project profiles live (inside each project vs a user-owned directory), given Peephole and Cogic must not be modified by this effort.
4. Permission to run subscription-backed headless pilots (usage allowance impact).
5. Whether API-key execution is ever acceptable; this document assumes **no**.
