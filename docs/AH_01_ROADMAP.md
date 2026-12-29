# AH-01 Roadmap

**Status:** proposal, revised by the investigation. Items AH-02 to AH-07 are not started. Each stage ends with a local branch and review before the next; none of them merges to `main` or pushes without approval.

## Recommended MVP (AH-02)

**Deterministic evidence verifier + telemetry normalizer**, with no agent runtime and no model calls.

Why this first: it is the smallest piece that is useful by itself, is verifiable offline, directly removes the "false PASS" and "report disagrees with raw data" risks, and is a prerequisite for every later stage and for the cost evaluation.

Scope:
1. `schemas/`: `verifier-result`, `evidence-manifest`, `telemetry-event` (with `UNKNOWN` quality markers).
2. `verifiers/`: median/spread statistics from raw files; SHA-256 manifest compare; exit-code capture; report-vs-raw numeric check (fails on any number not found in raw data within a declared tolerance).
3. `telemetry/`: normalizers for `claude -p --output-format json` and `codex exec --json` fixtures, versioned price table, cost columns (three, never merged).
4. A `verification-evidence` skill that tells an agent to call the verifiers and forbids setting PASS itself.
5. Tests including negative controls N1, N2, N3, N6 on fixtures; CI job added alongside the existing installer job.
6. Language decision (PowerShell vs Python stdlib) recorded in an architecture decision before coding.

Out of scope: orchestration, multi-agent, GitHub automation, any model invocation, any change to Peephole/Cogic.

Estimated added cost: none beyond developer time; dependencies: none beyond the chosen interpreter. (No effort or schedule estimate is given; none was derived from evidence.)

## Stages

| ID | Goal | Main outputs | Exit evidence | Depends on |
| --- | --- | --- | --- | --- |
| AH-02 | First automation MVP (above) | schemas, verifiers, telemetry normalizer, skill, tests, CI | Offline tests pass incl. N1, N2, N3, N6; no model calls | AH-01 |
| AH-03 | Agent role separation and verification | `agents/` role definitions (planner, implementer, read-only reviewer, reporter) with tool allowlists and context lists; reviewer independence rule; `claude -p`/`codex exec` adapters with output normalization, tested with a fake host | Fake-adapter tests; static context footprint per role; seeded-defect review fixtures prepared (run later) | AH-02 |
| AH-04 | Run state and approval management | run ledger, idempotency keys, locks, worktree-per-task, caps, gate requests, resume; policy docs for approval classes | N4, N5, N7, N9 pass with fake adapter; documented decision on whether a graph runtime trigger from the architecture doc has fired | AH-03 |
| AH-05 | Peephole application | `peephole.example.yaml` profile (kept here or user-owned), baseline/candidate flow, resource sweep and evidence-hash verifiers wired to profile, report-from-evidence generator, Draft PR step (gated) | Dry run on a copy or with commands stubbed; **no heavy tests run and Peephole not modified without separate explicit approval** | AH-04; owner access decisions |
| AH-06 | Cogic application and reusability check | `cogic.example.yaml`, AST/artifact hash verifiers, render/cache baseline flow, UI and extension-release checks as profile commands | Count of components reused unchanged vs project-specific; same constraints as AH-05 | AH-05 |
| AH-07 | Quantitative effect evaluation | Execute the evaluation plan on fixtures: arms M0, P1, S2, A3, H4, ablations, E1-E7, negative controls; cost report with three columns | Reported with `n` and `UNKNOWN` counts; owner-set thresholds fixed beforehand; subscription-backed pilot approved explicitly | AH-03..AH-06 |

## Changes to the original roadmap
- AH-02 is a **verifier + telemetry** MVP rather than an agent feature, because the investigation found no existing tool covering evidence-vs-claim checking and because it needs no model.
- Cost telemetry is part of AH-02 and AH-04 (not postponed to AH-07), because AH-07 cannot compare arms without it.
- A graph runtime (LangGraph or similar) is not on the path; it enters only if the triggers in the architecture proposal fire.
- Plugin packaging, OpenHands, Agent Framework, claude-code-action, and SDKs remain `DEFER`.

## Decisions needed from the owner
1. License for this repository (none today).
2. Verifier/controller implementation language.
3. Where real Peephole/Cogic profiles live.
4. Whether subscription-backed headless pilots may run (consumes plan allowance), and the allowed model(s).
5. Whether any API-key execution is ever acceptable (the plan assumes no).
6. Whether Claude Code OpenTelemetry may be enabled locally with the `console` exporter for telemetry fixtures.
