# AH-01 Current State of agent-harness

**Status:** investigation document. No product, skill, or installer code was changed.
**Observed:** 2026-12-29, `main` at `b089169` (Merge PR #6), working tree clean, branch `main...origin/main` in sync. Investigation branch: `feat/ah-01-architecture-investigation`.

Labels: **FACT** (observed in this repository), **INFERENCE**, **ASSUMPTION**, **DECISION**.

## 1. Inventory

| Area | Contents | Evidence |
| --- | --- | --- |
| Contract | `AGENTS.md` (canonical operating contract, core loop `UNDERSTAND -> ... -> REPORT`) | **FACT** |
| Adapter | `CLAUDE.md`: 5-line pointer to `AGENTS.md` and `skills/`; no Claude-only rules | **FACT** |
| Skills (9) | research, design-research, frontend-design, visual-critique, architecture, implementation, root-cause, verification, pr; each 37-56 lines of Markdown with `name`/`description` frontmatter | **FACT** |
| References | `engineering-sources.md`, `design-sources.md`, `verification-rules.md` | **FACT** |
| Templates | architecture decision, DESIGN, reference lock, root-cause report, verification report, visual critique report | **FACT** |
| Installer (v0.2) | `scripts/install.ps1`, `uninstall.ps1`, `doctor.ps1`, `scripts/lib/AgentHarness.psm1` (~490 lines, PowerShell) | **FACT** |
| Tests | `tests/installer-tests.ps1` (installer only) | **FACT** |
| CI | `.github/workflows/installer.yml`: PowerShell parse, installer tests, `git diff --check` on Windows (5.1 and pwsh) | **FACT** |
| Evals | `evals/README.md`: manual behavioral scenarios only; "No benchmark results or runner are defined yet" | **FACT** |
| License file | **None.** No `LICENSE` in the repository root | **FACT** |
| Tags | None (only two `backup/*` tags) | **FACT** |

Runtime dependencies: none beyond PowerShell 5.1+ and Git (installer). No package manifest, no third-party code vendored. Provenance of ideas is recorded in `docs/SOURCES.md` (concepts only; "no text or code copied").

## 2. Roles of AGENTS.md and CLAUDE.md

- `AGENTS.md` is the canonical, harness-neutral contract: instruction precedence, core loop, evidence/research, plan-before-risky-change, debugging order, and "no completion claim without fresh evidence".
- `CLAUDE.md` only redirects. Codex reads `AGENTS.md` natively. **DECISION (existing, v0.2):** neither file is installed globally; project instructions stay per project, and skills are installed as namespaced user-scope packages.

## 3. Skill relationships

Skills are procedures an LLM chooses to follow; there is no code that sequences them. Chains are documentation only:

```text
Feature:   research -> architecture -> implementation -> verification -> pr
Bug:       root-cause -> implementation -> verification -> pr
Visual:    design-research -> DESIGN.md -> frontend-design -> visual-critique -> verification -> pr
```

**FACT:** `design-research` has a human approval checkpoint (`PENDING`), and `visual-critique` has a bounded refinement loop (normally at most two passes). These are written instructions, verified only by manual behavioral scenarios in `evals/README.md`.

## 4. Installer, Codex and Claude Code integration

- **FACT:** copy-based, ownership-aware, self-contained packages named `agent-harness-<skill>`. Codex root `%USERPROFILE%\.agents\skills`; Claude root `%CLAUDE_CONFIG_DIR%\skills` or `%USERPROFILE%\.claude\skills`. State record outside host directories with content hashes; staged install with rollback; refuses reparse points, foreign or modified packages.
- **FACT:** preview by default; `-Apply` is explicit. Doctor reports `MANAGED_HEALTHY / DEGRADED / UNMANAGED_INSTALLED / NOT_INSTALLED` and states that model skill selection is not proven.
- **FACT (baseline run for this investigation):** `tests/installer-tests.ps1` was run on this checkout using only temporary fixtures and finished with `69 assertions` and exit code 0.
- **INFERENCE:** the installer is the most mature part of the repo; it is the only part with automated tests.

## 5. Project-level vs global application

| Mode | Mechanism today | Gap |
| --- | --- | --- |
| Global | Installer copies skill packages to the user skill roots | No profile or policy distribution |
| Per project | Project keeps its own `AGENTS.md`/`CLAUDE.md`; harness skills are used from the global install | **No project profile format** (commands, thresholds, evidence paths, approval rules). Skills say "discover commands from the repository" only |

## 6. Which layer is it today?

| Layer | Present? | Notes |
| --- | --- | --- |
| Prompt / Skill Layer | **Yes (core)** | 9 skills, 3 references, 6 templates |
| Engineering Policy Layer | **Yes, prose only** | `AGENTS.md`, `verification-rules.md`; nothing machine-enforced |
| Distribution (extra) | **Yes** | PowerShell installer/doctor |
| Agent Execution Runtime | **No** | README: "not ... autonomous framework" |
| Workflow Orchestration Layer | **No** | Chains are prose; no state, retries, or parallelism |
| Tool Integration Layer | **No** | No hooks, no GitHub/CI integration beyond its own workflow |
| Evaluation Layer | **Minimal** | Manual scenarios; no runner, no results; installer unit tests only |

## 7. Implemented vs only planned

| Capability | Implemented | Planned / stated only |
| --- | --- | --- |
| Skills and contract | Yes | |
| Windows installer / doctor / uninstall | Yes, tested | WSL bridging explicitly not done |
| Plugin packaging | No | Deferred in v0.2 design |
| Eval runner, skill quality measurement | No | README "Later roadmap" |
| Security, performance, database, deployment, accessibility skills | No | README "Later roadmap" |
| Hooks, subagent definitions, deterministic gate scripts | No | Not mentioned |
| Run state, resume, approvals as data | No | Not mentioned |
| Token/cost telemetry | No | Not mentioned |

## 8. Current vs target

| Target capability (AH-01 goal) | Today | Distance |
| --- | --- | --- |
| Planning | `architecture` skill and template | Small |
| Role-separated agents | None (one agent follows skills) | Large |
| Independent review | `pr` skill suggests; nothing enforces independence | Large |
| Deterministic verification | `verification` skill says choose commands; no scripts | Large |
| Performance baselines and regression | None | Large |
| Security verification | None | Large |
| Run state and resume | None | Large |
| Evidence-based reports | Templates exist | Medium (no validation) |
| GitHub PR/CI | `pr` skill, no automation | Medium |
| Approval gates | Prose (design checkpoint) | Medium |
| Automation effectiveness and cost evaluation | None | Large |

## 9. Observations to carry forward

1. **FACT:** no LICENSE file; redistribution terms are undefined. Needs an owner decision before any public reuse.
2. **FACT:** CI covers only the installer. Skill text, links, and templates have no automated check.
3. **INFERENCE:** the repo's strength is that behavior is host-neutral and evidence-oriented; any added runtime must not break that.
