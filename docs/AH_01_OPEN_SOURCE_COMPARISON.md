# AH-01 Open Source Comparison

**Status:** investigation document. Nothing was installed, executed, or called through a paid API. Sources were read through GitHub's API (`gh api`, read-only) and official documentation pages fetched on **2026-12-29**.

Labels: **FACT** (read from the cited source), **INFERENCE**, **UNKNOWN** (not verified in this pass; never read as "no"). Star counts were deliberately not used.

## 1. Candidates examined

| Project | Version / commit examined | License (repo metadata) | Primary sources |
| --- | --- | --- | --- |
| obra/superpowers | `v7.1.0` (2026-12-12); HEAD `522986d` | MIT | https://github.com/obra/superpowers (README, `skills/`, `hooks/`) |
| github/spec-kit | `v1.5.1` (2026-12-15); HEAD `571736d` | MIT | https://github.com/github/spec-kit (README, `docs/workflows/`, `docs/workflow-steps/types.md`) |
| langchain-ai/langgraph | HEAD `5069018`; latest release tag is a sub-package (`checkpointpostgres==3.3.1`), so the core version is **UNKNOWN** here | MIT | https://github.com/langchain-ai/langgraph (README, `libs/langgraph/pyproject.toml`) |
| microsoft/agent-framework | `python-1.29.0` (2026-12-18); HEAD `0a4e3ab` | MIT | https://github.com/microsoft/agent-framework (README) |
| anthropics/claude-code-action | tag `v1`; HEAD `b470360` | MIT | https://github.com/anthropics/claude-code-action (README, `docs/usage.md`) |
| Claude Agent SDK (Python) | `v0.2.205` (2026-12-24); HEAD `6194733` | MIT | https://github.com/anthropics/claude-agent-sdk-python |
| Claude Agent SDK (TypeScript) | `v0.3.358`; HEAD `d4a2192` | GitHub API reports **no detected license: UNKNOWN** | https://github.com/anthropics/claude-agent-sdk-typescript |
| openai/openai-agents-python | `v0.30.0` (2026-12-24); HEAD `5dbd7c0` | MIT | https://github.com/openai/openai-agents-python; https://openai.github.io/openai-agents-python/ |
| OpenHands/OpenHands | `v1.60.0` (2026-12-24); HEAD `0451ea0` | MIT per repo metadata; license of any `enterprise/` subtree not checked: **UNKNOWN** | https://github.com/OpenHands/OpenHands |
| Agent Skills specification | HEAD `83021e2` (no releases) | Apache-2.0 | https://github.com/agentskills/agentskills |

Host documentation used for subscription/billing questions: Claude Code `legal-and-compliance`, `headless`, `costs`, `monitoring-usage` pages (https://code.claude.com/docs/en/); OpenAI Codex `noninteractive` and `auth` pages (https://developers.openai.com/codex/).

## 2. Per-project findings

### 2.1 Superpowers (skills methodology)
- **Purpose (FACT):** a development methodology delivered as composable skills plus an initial instruction that makes the agent use them: brainstorm/spec -> plan -> subagent-driven execution with per-task review -> branch finish.
- **Definition (FACT):** `skills/*/SKILL.md` (14 skills incl. `subagent-driven-development`, `systematic-debugging`, `verification-before-completion`, `using-git-worktrees`, `writing-skills`); per-host plugin manifests for roughly 15 hosts (Claude Code, Codex, Cursor, Gemini CLI, Copilot CLI, OpenCode ...). Hooks directory with a session-start hook.
- **State / resume / retry:** a "ledger" and plan workspace are mentioned in `subagent-driven-development`; there is no resumable run engine (**INFERENCE** from the repo tree; no state store code seen).
- **Human-in-the-loop (FACT):** the skill instructs continuous execution and "rulings, not stalls"; it stops only for irreversible/destructive actions, security-sensitive actions, external side effects such as merge/push/publish, or a broken plan. **Relevance:** this is more autonomous than agent-harness's explicit checkpoints; any adoption must keep our approval gates.
- **Safety (FACT):** instruction-level only. **Telemetry (FACT):** an optional visual-companion logo request carries the version; disable with `SUPERPOWERS_DISABLE_TELEMETRY` (also honors `DISABLE_TELEMETRY`).
- **Cost/subscription:** runs inside the host agent; cost is whatever the host bills. Subagent-per-task increases context creation (**INFERENCE**).
- **Overlap with agent-harness:** high (skills, TDD, debugging, verification, review). Redistribution allowed (MIT, with notice). Our `docs/SOURCES.md` already records concept-only adaptation.

### 2.2 Spec Kit (spec-driven process toolkit with a workflow engine)
- **Purpose (FACT):** structured processes, templates, and documented outcomes for coding agents; processes: spec-driven delivery, bugfix, assessment.
- **Execution (FACT):** `specify` CLI (`uv tool install specify-cli`), requires Python 3.11+ and uv; PowerShell scripts are the Windows default. Integrations for many coding agents.
- **Workflow engine (FACT):** YAML workflows with step types `command`, `prompt`, `shell`, `github` (label), `gate`, `if`, `switch`, `while`, `do-while`, `fan-out`, `fan-in`, `workflow`. Runs have IDs and persisted state; `specify workflow resume <run_id>`; gate verdicts can be supplied as inputs; completed occurrences are replayed on resume; rejection can abort, skip, or pause for retry.
- **Gaps (INFERENCE):** retry budgets, cost accounting, and independent-review semantics were not found in the pages read; `capture_max_bytes` bounds captured output only.
- **Overlap:** this is the closest existing tool to our "run state + approval" need and has the same human-gate concept. It is process-centric (specs), not evidence/verification-centric.

### 2.3 LangGraph (programmable orchestration)
- **Purpose (FACT):** low-level orchestration for stateful, long-running agents: durable execution, interrupts for human-in-the-loop, memory, optional LangSmith observability/deployment.
- **Dependencies (FACT):** core pins `langchain-core`, `langgraph-checkpoint`, `langgraph-sdk`, `langgraph-prebuilt`, `xxhash`, `pydantic`; SQLite and Postgres checkpointers are separate packages.
- **Model/provider:** LangGraph itself does not call a model; nodes may call anything, including a CLI subprocess (**INFERENCE**). Using its LangChain model integrations needs provider API keys.
- **Windows/WSL, local run:** **UNKNOWN** (not verified on this machine); pure-Python, so expected to work locally (**INFERENCE**).
- **Cost:** the OSS library is free; LangSmith/deployment are separate services (not evaluated). Model calls are billed by whichever credentials the nodes use.
- **Overlap:** state, resume, human interrupt. Not overlapping on policy, skills, or verification.

### 2.4 Microsoft Agent Framework
- **Purpose (FACT):** multi-language (Python, .NET) framework for agents and graph-based multi-agent workflows (sequential, concurrent, handoff, group), with checkpointing, middleware, built-in OpenTelemetry, multiple providers, and Foundry hosting.
- **Windows:** .NET/Python implied; explicit Windows support statement not read: **UNKNOWN**.
- **Cost:** library free (MIT); Foundry hosting is a paid service (not evaluated); provider keys needed for models.
- **Overlap/fit:** heavier and more enterprise/Azure-oriented than needed; duplicates LangGraph's role. **Not a first choice** for a Windows-first, Claude Code + Codex setup (**INFERENCE**).

### 2.5 claude-code-action
- **Purpose (FACT):** a GitHub Action running Claude Code on PR/issue events (review, implement, answer), on the user's own runner; structured outputs; progress tracking.
- **Auth (FACT):** inputs `anthropic_api_key` or `claude_code_oauth_token`, plus Bedrock/Vertex via OIDC. Default permission mode is `auto` with a safety review (documented in `docs/usage.md`); `--max-turns`, `--allowedTools` via `claude_args`.
- **Subscription question:** Anthropic's compliance page states that developers building products or services, including with the Agent SDK, should use API-key authentication, and that signing in the unmodified Claude Code binary with one's own subscription is not restricted. Whether an OAuth-token GitHub Action run is billed against plan limits or is acceptable for this use is **UNKNOWN**; verify before use.
- **Overlap:** CI/PR integration only. Candidate to ADOPT later for the GitHub layer, but billing is unresolved.

### 2.6 Claude Agent SDK (Python / TypeScript) and Claude Code headless
- **FACT:** the SDK bundles the Claude Code CLI; offers `query()`, `ClaudeSDKClient`, hooks (e.g. `PreToolUse` deny), custom tools, `allowed_tools`/`disallowed_tools`, `permission_mode`, `can_use_tool`. `claude -p` supports `--output-format json|stream-json`, `--json-schema`, `--resume`, `--max-budget-usd`, `--max-turns`; the JSON result includes `total_cost_usd` and per-model breakdown, documented as a client-side estimate. `--bare` mode skips hooks/skills/CLAUDE.md discovery and uses `ANTHROPIC_API_KEY`, not the subscription login.
- **Without `--bare` (FACT):** `claude -p` discovers project hooks/MCP servers even in an untrusted folder with no trust prompt. **Safety consequence:** running it against an untrusted checkout is a code-execution surface.
- **Subscription vs API (FACT):** see Section 4.
- **Overlap:** execution adapter candidate. The SDK adds a Python/TS dependency; the CLI alone needs none.

### 2.7 OpenAI Agents SDK
- **Purpose (FACT):** lightweight multi-agent framework (agents, handoffs, guardrails, tracing); MIT.
- **Cost:** model calls use OpenAI API credentials (billed per token). Usage object provides `request_usage_entries`; when a failed attempt reports no usage, the entry shows zero tokens although the true count is unknown (FACT, official usage docs). This is a concrete example of why "unmeasured" must be `UNKNOWN`, not `0`.
- **Default tracing destination:** not verified in this pass: **UNKNOWN** (check before use; tracing may send data to a vendor service).
- **Fit:** provider-specific to OpenAI models by default; no benefit over the Codex CLI for our subscription-based workflow (**INFERENCE**).

### 2.8 OpenHands
- **FACT:** an agent platform that can run locally, in Docker, or on servers, and can drive several agent backends (it lists Claude Code, Codex, and ACP-compatible agents); bring-your-own-LLM.
- **Fit:** an entire product (UI, sandbox, backends). Far larger than needed; **DEFER**.

### 2.9 Agent Skills specification
- **FACT:** specification and docs for the `SKILL.md` format (Apache-2.0). Both Claude Code and Codex document native skill discovery (see `docs/V0.2_INSTALLATION_DESIGN.md`).
- **Fit:** agent-harness skills already use this format. **ADOPT** as the format, track the spec for frontmatter changes.

## 3. Comparison matrix

`Y` = confirmed from source, `N` = confirmed absent in what was read, `?` = UNKNOWN.

| Criterion | Superpowers | Spec Kit | LangGraph | Agent Framework | claude-code-action | Claude Agent SDK / `claude -p` | OpenAI Agents SDK |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Skills/agent definition | `SKILL.md` | templates, commands, YAML workflows | Python graph code | Python/.NET code, declarative agents | prompt + `claude_args` | code + CLI settings, skills | Python code |
| Task distribution | subagent per task (prompt-level) | `fan-out`/`fan-in` | graph nodes, parallel branches | graph workflows | one job per event | subagents via CLI/SDK | handoffs |
| Run state | ledger in prose | persisted run dir + run ID | checkpointers | checkpointing | N (stateless job) | session files, `--resume` | sessions (details `?`) |
| Interrupt / resume | N | Y | Y | Y | N | Y (`--resume`) | ? |
| Human gate | stop conditions in prose | Y (`gate` step) | Y (interrupts) | Y (stated) | PR review by humans | `can_use_tool`, permission modes | guardrails/approvals (`?`) |
| Failure/retry | prose | rejection: abort, skip, pause for retry | by graph design | ? | rerun workflow | `--max-turns`, `--max-budget-usd` | ? |
| Permissions/safety | instruction-level | gate; scripts run in user shell | none by itself | middleware | auto-mode safety review | allow/deny lists, hooks, `PreToolUse` | guardrails |
| GitHub/CLI integration | Y (many hosts) | Y (`github` step, many agent CLIs) | N | ? | Y (native) | CLI Y; GitHub via action | N |
| Model/provider lock-in | none | none | none (nodes decide) | none (many providers) | Anthropic (plus Bedrock/Vertex) | Anthropic | OpenAI by default |
| Windows | host-dependent | Y (PowerShell scripts) | ? | ? | runs on GitHub runners | Y (Claude Code on Windows) | ? |
| Install weight | plugin, no runtime | Python 3.11 + uv | Python + packages | Python or .NET | workflow YAML | CLI only, or + Python/TS pkg | Python pkg |
| Local, no API key | host-dependent | Y (uses your agent CLI) | Y if nodes call a CLI | ? | N (CI) | CLI + subscription login Y; SDK/`--bare` needs API key | N (API key) |
| License | MIT | MIT | MIT | MIT | MIT | MIT (py) / `?` (ts) | MIT |
| Overlap with agent-harness | skills (high) | process + state (medium) | state (low) | state (low) | CI (low) | execution (low) | execution (low) |

## 4. Subscription vs API cost (do not conflate)

| Question | Finding | Source / status |
| --- | --- | --- |
| Interactive Claude Code with a subscription | Allowed; OAuth is "intended exclusively for purchasers of ... subscription plans" for ordinary use of Claude Code and native apps | **FACT**, Claude Code `legal-and-compliance` |
| Products/services built with the Agent SDK | Should use API-key auth (Console or a supported cloud provider); third parties may not route requests through plan credentials for their users | **FACT**, same page |
| Your own scripts calling the unmodified `claude -p` CLI under your login | The page says an end user signing in to the unmodified binary with their own subscription is not prevented. How headless runs count toward plan limits: not read | Allowed per text; plan accounting **UNKNOWN** |
| `claude --bare -p` | Does not use the subscription login; needs `ANTHROPIC_API_KEY` | **FACT**, `headless` |
| `/usage` estimated cost on Pro/Max/Ultra | "isn't your bill" | **FACT**, `costs` |
| Codex CLI auth | Codex accepts ChatGPT sign-in or API key; OpenAI states API keys are the right default for automation; `codex exec --json` emits JSONL events | **FACT**, Codex `auth`/`noninteractive`; whether headless runs under ChatGPT sign-in count against plan limits: **UNKNOWN** |
| OpenAI Agents SDK, LangGraph model nodes, Agent Framework | Need provider credentials for model calls; billed per token to the key owner | **INFERENCE** (library design); exact billing is the provider's |

**DECISION for AH-02+:** the default execution adapter drives the **user's own, unmodified CLIs** (`claude`, `codex`) under the user's own login. SDKs and Actions that need API keys are out of scope until the user explicitly approves API spend.

## 5. Reuse classification

| Capability | Source | Class | Reason |
| --- | --- | --- | --- |
| `SKILL.md` format | Agent Skills spec, both hosts | **ADOPT** | Already used |
| Skill methodology ideas (TDD, review per task, systematic debugging) | Superpowers | **ADAPT** | Concepts only; keep our approval gates; do not copy its "never stop" default |
| Spec/plan artifacts | Spec Kit | **DEFER** | Overlaps `architecture` skill; revisit if feature specs become a bottleneck |
| Run IDs, persisted state, gate/resume semantics | Spec Kit workflow engine design | **ADAPT** | Borrow the model (run dir, verdict inputs, replay completed steps); implement a tiny version |
| Durable graph runtime | LangGraph | **DEFER** | Add only if file-based state proves insufficient (see criteria in the architecture proposal) |
| Enterprise workflow framework | Agent Framework | **DEFER** | Heavier than needed, no Windows/CLI-subscription advantage |
| GitHub PR/CI agent | claude-code-action | **DEFER** | API-key billing and OAuth acceptability unresolved |
| Headless CLI execution (`claude -p`, `codex exec --json`) | Host CLIs | **ADOPT** (as adapter targets) | No new dependency; JSON usage output available |
| Claude Agent SDK | Anthropic | **DEFER** | API-key path; CLI covers current need |
| OpenAI Agents SDK | OpenAI | **DEFER** | API-key, provider-specific |
| Full agent platform | OpenHands | **DEFER** | Product, not a component |
| Deterministic verification scripts, evidence schema, cost telemetry, profiles, approval policy | none found | **BUILD** | No candidate covers evidence-vs-claim verification |
| OpenTelemetry attribute vocabulary | OTel GenAI conventions, Claude Code telemetry | **ADAPT** | Reuse names where they exist |

## 6. Gaps in this investigation
- Windows support for LangGraph and Agent Framework, and default tracing destinations of the OpenAI Agents SDK, were not verified.
- No project was installed or run; claims are from source and documentation reading only.
- Plan-limit accounting for headless runs is not documented in the pages read.
