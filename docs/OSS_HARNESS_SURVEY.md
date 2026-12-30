# Open-source based AI development environment: source-level survey, measurements, and a staged benchmark plan

Update 2026-12-31: Stage 0 for Serena and RTK was run afterwards: see `OSS_STAGE0_RESULTS.md` (both failed their pre-declared gates).

Status: **research and plan only.** Nothing was installed, configured, forked or run beyond reading source, GitHub metadata and local files. No AI call was made for this survey. What was measured is stated in section 3 (all on local data, deterministic); what is not measured is marked **UNMEASURED**. The frozen Agent Harness engine is not extended; its assets are reused only where listed in section 9.

Sources read: shallow clones of `obra/superpowers` (522986d), `oraios/serena` (8fbaa08), `rtk-ai/rtk` (71ee889, branch `develop`), `openai/codex-plugin-cc` (db52e28), `microsoft/playwright-cli` (030f1f2), the npm package `ccusage@20.1.7`, the `anomalyco/opencode` README and issues; GitHub issue searches (counts are search hits, not triaged bugs).

## 1. Candidate comparison

| | Superpowers 7.1.0 | Serena 2.1.0 | RTK 1.4.0 | OpenCode 2.7.0 | codex-plugin-cc 1.0.6 | Playwright CLI 0.1.27 | ccusage 20.1.7 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| What it is | Skills library plus a SessionStart hook: brainstorm -> plan -> subagent-driven TDD -> review | MCP server over language servers (SolidLSP): outline, symbol bodies, references, rename, symbolic edits | Rust CLI plus a PreToolUse hook that rewrites shell commands to filtered `rtk <cmd>`; SQLite tracking; optional API proxy | A separate coding agent (TUI/desktop), its own providers | Claude Code plugin: slash commands that call the local Codex CLI through `codex app-server` | Browser-automation CLI plus skills (snapshots kept out of the model context) | Reads local agent logs, reports tokens and list-price cost |
| Licence | MIT | App GPL-3.0-or-later, SolidLSP MIT (contribution agreement file present) | Apache-2.0 for `rtk-oss`; the default edition also contains BUSL-1.1 parts (engine, proxy). Production use is free; resale is not | MIT | Apache-2.0 | Apache-2.0 | MIT |
| Stars / last push / open (issues + PRs) | 346k / 2026-12-25 / 252 | 33k / 12-28 / 182 | 92k / 12-30 / 1,791 | 238k / 12-30 / 3,850 | 36k / **2026-07-08** / 577 | 16k / 12-29 / n/a | 20k / 12-30 / 10 |
| Windows | Hook runs through a `run-hook.cmd` wrapper (works in Git Bash); open Windows issues (path with `&`, #2823) | Works via `uvx`; open Windows issues (PowerShell language server outlives the session, Smart App Control blocks `serena.exe`, cp932 hook decoding) | Native Windows binary (winget) and native `rtk hook claude`; many open Windows issues (e.g. `tree` crash, spawn limits) | Desktop exe; 833 open issues match "windows" | Named-pipe broker; **114 open Windows hits**: zombie brokers, a stop-review gate that hangs 900 s without a Codex login | Node >= 20; browser only, no Electron launcher | Verified here (5 s) |
| Context mechanism | Adds text: `using-superpowers` (3.2 KB) injected at every start/clear/compact; 15 skills (152 KB) loaded on demand; subagents isolate work | Replaces whole-file reads with symbol-level results; adds about 17 KB of tool descriptions (about 4.3k tokens, schemas extra) and a long Claude-Code context prompt | Shrinks command output before the model sees it; keeps raw output for recovery (`rtk recall`) | n/a (different host) | Moves review work to another model | CLI output instead of MCP schemas | Measurement only |
| Token accounting | none | character-count estimator only | `rtk gain`: **open bug #5643** measures Vitest savings against the JSON report RTK itself requests, overstating by several times | provider-level | none | none | per class (input, output, cache write/read, reasoning); Codex and Claude |
| Subscription use | Works inside Claude Code | Works inside Claude Code | Works inside Claude Code and Codex | Unclear: a wrapper provider around `claude -p` exists; policy for subscriptions **UNVERIFIED** | Uses the Codex login (ChatGPT subscription counts toward Codex limits) | n/a | n/a |
| Maintainer activity | Very active; **PR rejection rate stated as 94 %**, skill rewording PRs not accepted | Active (CLA, issues triaged) | Very active, large backlog | Very active, huge | **Stale**: no push since July, Dec issues open | Active | Active |
| Source-level tuning surface | Markdown skills (fork/own plugin); hook script | Python: contexts/modes YAML (config), tool prompts (prompt-level), language-server adapters (source) | TOML filters with inline tests (config-level), Rust filters (source), hook registry | Large Rust/TS monorepo | Small JS (63 files) | Skills and CLI | Rust |

## 2. Per-candidate source-level findings

**RTK.** Hook (`src/hooks`, `hooks/claude`): since v0.37 `rtk init -g` registers the native command `rtk hook claude` (the shell script is legacy and needs `jq`); the matcher is `Bash` only, so Claude's own Read/Grep/Glob and, if Bash is missing, PowerShell commands are not touched. Filters: 100+ commands; TOML filters are line-stripping rules with inline tests; Rust modules for the big ones. The Vitest module forces `--reporter=json`, parses it, prints failures, and falls back in three tiers (JSON, regex, passthrough). Raw output is kept for failures (`rtk recall <hash>`, SQLite by default). Telemetry is off by default. Verified-by-reading open defects relevant to us: **#5652** the text fallback drops the assertion and source location for a failing test; **#5643** the gain figure for Vitest is measured against the injected JSON, not against what the user would have seen (their example: a real saving of about 53 tokens reported as 202); **#4644** (labels `bug`, `priority:high`, `security`) a rewrite makes the host match `permissions.ask` rules against the rewritten command, so `Bash(git push:*)` stops prompting (documented host behaviour); **#5420** a variable assignment can be rewritten into `rtk NAME=...`. Our own settings keep an allow-list only, but the ask-rule bypass matters for any future ask rule.

**Serena.** Python MCP server; `src/solidlsp` is an MIT language-server client with per-language adapters; `src/serena/tools/symbol_tools.py` implements overview, `find_symbol` (with `include_body`, depth, `max_answer_chars`), references, implementations, declaration, diagnostics, `replace_symbol_body`, insert, rename and `safe_delete`. For TypeScript it installs `typescript-language-server` 5.1.3 into its own folder with npm (so Node must be present; the language server is not our global one). The `claude-code` context excludes the file/shell tools that Claude Code already has and sets a long prompt that forbids `Read`/`Edit` on code. Side effects to plan for: a `.serena/` folder inside every project it is activated in, a web dashboard that opens by default (`web_dashboard_open_on_launch`), optional onboarding and memories. Independent evidence on behaviour: discussion #1491 (one user, 21,089 tool calls over 192 sessions) found Serena used in only 35 % of sessions and 18 % of symbol queries followed by a plain `Read` of the same file; the project's own evaluation lets the agent grade itself (call counts and payload sizes, no end-to-end token or success measurement). Open TypeScript defects include **#2357** (`rename_symbol` applies stale ranges after an edit and corrupts a file) and **#2372** (`safe_delete_symbol` deletes a function assigned to a property).

**Superpowers.** Pure plugin. `hooks/session-start` reads `using-superpowers/SKILL.md` and injects it as context on `startup|clear|compact`; that skill says to invoke a skill "even at a 1 % chance", including before clarifying questions. Heavy skills (`subagent-driven-development` 20 KB, `executing-plans` 20 KB, `brainstorming` 18 KB) define a multi-subagent workflow. Brainstorming is interactive by design, so a fixed non-interactive benchmark prompt cannot run the whole workflow; only individual skills (TDD, systematic-debugging, verification) can be tested alone. Issue #2809: the hook ignores the `name-only` override and always injects the full text. Upstream contribution rules (AGENTS.md) reject skill restructuring, project-specific skills and speculative fixes; any tuning stays in a fork or a private plugin.

**codex-plugin-cc.** About 3,000 lines of Node around a broker that talks to `codex app-server`; commands `review`, `adversarial-review`, `rescue`, `transfer`, `status`, `result`, `cancel`; an optional Stop-hook review gate (timeout 900 s). It adds background jobs and a structured review schema over what the native `codex review` / `codex exec` already do (both verified on Windows in the Codex trial). Maintenance has stalled while Windows issues pile up.

**OpenCode.** An alternative host, not an add-on: adopting it means leaving Claude Code and Codex, the exact tools whose subscriptions and workflows this project uses, in a 1.1 GB repository with 833 open Windows-related issues.

**Playwright CLI.** Browser-oriented (open, snapshot, click by element ref; `attach --cdp` to Chrome/Edge); the README does not mention Electron. Cogic's end-to-end harness launches the VS Code/Electron webview through `playwright-core` `_electron`, which the CLI does not replace.

**ccusage.** Adopted already (section 3 of `DEV_ENV_LOG.md`): reconciles exactly with a hand sum of the local logs for Claude and merges Codex.

**Better candidates found while reading (no new tool needed):** (a) Vitest 4.1.11 already ships an `agent` reporter and switches to it by itself when `CLAUDECODE`/`AI_AGENT` is set (std-env detection) - this is the real baseline any Vitest compressor must beat; (b) Claude Code's own LSP tool (installed) and subagents/Explore for exploration; (c) session hygiene (`/clear`, compaction, task-sized sessions), see 3.3. `ast-grep` (MIT, active) is a structural search/rewrite CLI worth a later look for Cogic refactors; not evaluated.

## 3. Measurements (deterministic, no AI; local data, 2026-12-31)

### 3.1 What the commands print (Peephole PR #86 clone, Vitest 4.1.11)
| Command | Output | ~tokens (bytes/4) |
| --- | --- | --- |
| `vitest run` as run inside Claude Code (agent reporter, 3,374 passing tests) | 260 B / 7 lines | 65 |
| same, human default reporter | 32,445 B / 293 lines | 8,111 |
| same, `--reporter=dot` | 82,416 B | 20,604 |
| same, `--reporter=json` (what RTK's Vitest filter asks for) | 1,192,988 B | 298,247 |
| 3 failing + 1 passing test, agent reporter | 2,018 B / 76 lines: **keeps assertion text, expected/received diff, source frame and thrown error** | 504 |
| same, human default | 3,607 B | 901 |
| `lint` / `typecheck` / `format:check` (pass) | 33 / 137 / 118 B | 8 / 34 / 29 |
| `tsc` with one error | 227 B | 56 |
| `git diff base..head` (a 10-file PR) / `git log -20` / `git log -20 --oneline` | 31,115 / 31,564 / 1,735 B | 7,778 / 7,891 / 433 |

Conclusion: for Peephole the "huge test output" bottleneck is already solved natively when Vitest runs inside Claude Code; a compressor has little left to remove there (and RTK's own filter would first ask for a 1.2 MB report). Where output is large: `git diff` and `git log` without `--oneline`.

### 3.2 What the real sessions read (Claude Code logs; counts of tool results, content not read)
| | Cogic | Peephole |
| --- | --- | --- |
| Tool results | 2,584 calls, 2.89 M chars | 1,554 calls, 2.26 M chars |
| Largest shares | shell commands starting `cd ...` 32 %; `Read` 18.6 %; `sed` ranges 13.7 %; shell `grep` 8.5 %; `Grep` 5.7 %; `cat` 4.1 % | shell `cd ...` 39 %; PowerShell 33.5 %; `Read` 16 % |
| Code-reading share (Read + sed + cat + grep + Grep) | about 51 % | about 18 % |
| `Read` calls that were whole-file / repeat reads of a file already read in the same session | 68 % / 43 % | 22 % / 52 % |
| Tool results that touched the seven largest Cogic files (CanvasPane 330 KB, scene 149 KB, App 130 KB, analyze 119 KB, Inspector 85 KB, CodeGraphPanel 69 KB, obstacleRoute 54 KB) | 29.4 % of all tool-result characters; almost all by line ranges (`sed -n`, `Read` offset/limit, grep), none as whole-file reads; one session dominates | - |
Caveat: these logs contain mostly one or two long sessions per project; shell commands beginning with `cd` hide what was run.

### 3.3 Where the tokens actually go
| | Cogic | Peephole |
| --- | --- | --- |
| Model responses analysed | 2,158 | 1,043 |
| Median / p90 / max context per response | 419k / 811k / 967k | 372k / 832k / 966k |
| Share of input-side tokens spent in responses whose context was above 400k | **75.5 %** | **69.2 %** |
| above 200k | 94 % | 94 % |
Across 8 days ccusage reports 2.5 billion tokens, 99 % of them cache reads (list-price estimate under standard cache multipliers: cache reads about four fifths of the estimated cost, output about a tenth, cache writes about a tenth; **an assumption, not billing**). The cost driver is *context length times number of turns*; every tool result stays in the context for all later turns. This makes session length the first-order lever, and per-command compression a second-order one. (Real subscription consumption is not observable locally.)

### 3.4 Structure of Cogic's large files (TypeScript compiler API)
| File | Size | Largest top-level symbol | Largest nested unit | Outline top-level / with nested |
| --- | --- | --- | --- | --- |
| `CanvasPane.tsx` | 330 KB (6,513 lines) | `CanvasPane` 230 KB = 70 % | `snapshot` 15 KB | 3.4 KB / 8.2 KB |
| `scene.ts` | 149 KB | `GraphScene` 134 KB = 90 % | `rebuildEdges` 18 KB | 0.8 KB / 3.0 KB |
| `App.tsx` | 130 KB | `App` 112 KB = 86 % | `onMessage` 12 KB | 1.9 KB / 4.7 KB |
| `analyze.ts` | 119 KB | `buildActiveFileGraph` 68 KB = 57 % | `walk` 6 KB | 2.3 KB / 4.2 KB |
| `Inspector.tsx` | 85 KB | `InspectorCore` 62 KB = 73 % | `sectionNodes` 23 KB | 1.5 KB / 2.1 KB |
Consequence: symbol retrieval at the top level (`find_symbol CanvasPane` with body) returns 230 KB, i.e. no saving. A gain exists only from (a) line-ranged outlines (3-8 KB for a 330 KB file) and (b) nested-symbol retrieval (units of 6-23 KB). Both can be approximated with the Claude Code LSP `documentSymbol` plus ranged reads, so Serena's *marginal* value over the already installed LSP tool is the part to measure, not its whole value.

## 4. Fit for Cogic and Peephole
| Need | Best match today | Evidence / gap |
| --- | --- | --- |
| Cogic: navigate 330 KB components, avoid full-file reads | Outline + nested symbol retrieval (Serena, or LSP `documentSymbol` + ranged `Read`) | Reads are already ranged (3.2); possible saving is bounded by the 29 % share and by the single-giant-symbol structure (3.4); **UNMEASURED** for Serena |
| Cogic: impact of a change (references) | Claude Code LSP `findReferences` (installed); Serena `find_referencing_symbols` | overlap; Serena adds rename/safe-delete (with open corruption bugs on TS) |
| Cogic: WebGL / React Flow checks | existing Playwright `_electron` scripts | Playwright CLI does not launch Electron; no gain shown |
| Peephole: large Vitest output | native Vitest agent reporter (already active in Claude Code) | measured 65-504 tokens; RTK adds nothing here and has open bugs in its Vitest path |
| Peephole: PostgreSQL / gVisor results | project scripts producing summaries; not measured | **UNMEASURED**: needs a corpus of real `psql` / gVisor logs |
| Peephole: security / resource-cleanup / concurrency review | Codex cross-review (trial running: 3 real defects of 5 in PR #86, CI 0 of 5) | per-PR record; no plugin needed |
| Both: repeated build/check output | already small (3.1) | only `git diff`/`git log` are large: use `--stat`, `--oneline`, range diffs (config/habit) |
| Both: long sessions | session hygiene, subagents for exploration | 70-76 % of tokens at context > 400k |

## 5. Where tuning can come from (three levels, kept separate)
| Level | Examples | Cost | Technical contribution | Candidates |
| --- | --- | --- | --- | --- |
| L1 configuration only | RTK `awareness.level`, per-command exclusions; Serena context/mode choice, dashboard off, project excludes; Vitest reporter flags; `git log --oneline` habits; session policy | minutes; no code | none beyond choosing well | all |
| L2 skill / plugin / filter authoring | RTK TOML filters with inline tests; Serena tool-description overrides and mode YAML; our own skills; a private Superpowers subset | hours; testable offline | new behaviour on top of upstream, can live in our repo | RTK (filters for `git`, `gh`, `psql`), Serena (descriptions), Superpowers (fork) |
| L3 upstream source change | RTK `vitest_cmd.rs` text fallback (#5652) and gain baseline (#5643); Serena TypeScript adapter defects (#2357, #2372) or a measured nested-symbol default | days; Rust/Python; review and CLA | real fixes to reproduced defects; **only** where we actually use the feature | RTK Vitest (we would not use it: native reporter wins); Serena TS (only if Serena survives stage 0-1) |
No L3 contribution is justified yet. Upstream rules to respect: Superpowers accepts few PRs (issues must be experienced and human-summarised); Serena has a contributor agreement; RTK has 1,791 open items, so a fix needs a clean reproduction (their issue template already contains ones).

## 6. Comparison design (A / B / C), what it can and cannot separate
- **A** = Claude Code as configured now (Git Bash set, LSP plugin, native Vitest reporter, our skills). **B** = A plus the unmodified upstream tool at a pinned version and default configuration. **C** = B plus our tuning, added in the order L1, L2, L3 (C1, C2, C3), each level kept only if it beats the previous one by more than the noise below.
- A-B = effect of adopting the tool; B-C = effect of our tuning (by level); A-C = final environment. Same model, prompt, start commit, tool permissions (shell included), acceptance test and budget in every arm; the harness-specific difference found in AH-18 (shell and review structure) must not recur: for a tool that changes the tool set, the tool list of each arm is recorded from the `init` event (zero-token probe) and every arm has the same shell.
- Measured per run: tokens by class and per response context (ccusage plus the logs), list-price estimate kept apart from subscription use (not observable), wall time, tool calls and bytes returned by tool, repeat reads, acceptance and regression results, retries, interventions, setup minutes and maintenance minutes.
- Measurability of each candidate: **RTK** yes at stage 0 (captured outputs; `rtk pipe --filter` works on stdin, no hook needed) and at stage 1; **Serena** yes at stage 0 (bytes returned for scripted symbol queries against the known file structure) and stage 1; **Superpowers** only per skill (interactive workflow cannot run under a fixed prompt) and its cost is in extra turns; **codex-plugin-cc** only as a review-yield count (same as the running trial); **OpenCode / Playwright CLI** not meaningfully measurable inside the current subscriptions.

## 7. Staged validation plan with stopping rules
Principle from AH-18: model variation between identical runs reached 47 % in tokens, so one run per arm proves nothing; and a tool can pass its own benchmark while hurting the task.

**Stage 0 - no AI (hours).** Corpus and instruments:
- RTK: a corpus of real command outputs captured from Peephole and Cogic (passing and failing Vitest, tsc, eslint, `git diff`, `git log`, `gh`, install logs) plus synthetic **injected-defect cases** (an assertion line, a file:line, an exit code, the 11th of 12 failures). Metrics: compression ratio and **error-information retention** (required lines present). Pass: at least 40 % smaller overall and 100 % retention on injected cases, else stop. Expected from section 3: little to gain on Vitest; `git` and install commands may pass.
- Serena (needs approval: `uvx` run on a **copy** of Cogic, so no `.serena/` appears in the product repo): bytes returned and symbol-resolution accuracy for 20 scripted lookups in the five large files (overview, nested method, references), versus the same lookup by ranged `Read`; start-up time and memory of the language server; behaviour with the already installed LSP tool. Pass: at least 50 % fewer bytes with correct answers in at least 19 of 20, else stop.
- Context hygiene (no tool): extend the existing log scripts into the PR record (peak context, responses above 400k).
**Stage 1 - AI, small paired micro-tasks (only for tools that passed Stage 0).** 2 tasks per repo from the real backlog (not the frozen AH-18 tasks), fixed start commits, hidden acceptance tests. 3 runs per arm (A, B, C1) in a randomised order, one fresh clone each. Cap per run: 300k input-side tokens and 30 minutes. Stop rules: any arm with acceptance failures that A does not have, after 2 runs -> stop that arm; after 2 runs per arm, if the arms are within the A-to-A spread already seen (run A twice to establish it) -> stop and report no effect; total stage cap 2.0 M tokens per tool. Adopt to Stage 2 only if the median token reduction exceeds the A-A spread, acceptance is equal, and wall time is not worse.
**Stage 2 - real development (4-6 weeks).** Use the tool for alternating PRs (toggle per session), record the PR record fields plus peak context and tool-result bytes from the logs; at least 10 PRs per arm before any claim; report medians and ranges, never a mean of few. Keep only if setup plus maintenance time is below the measured saving in minutes and tokens; otherwise remove it. Maintenance budget stated up front: at most 1 hour per month per tool.
**Always:** record results as they come, including negative ones; never count a tool's own savings counter as evidence (RTK `gain` and Serena's estimator are not baselines); no stage starts without approval for installs and AI calls.

## 8. Installation and maintenance cost (estimates; none measured)
| | Setup | Recurring | Footprint |
| --- | --- | --- | --- |
| RTK | 30-60 min (winget, `rtk init -g`, uninstall test) | hook/version upgrades; backlog of Windows bugs | edits `settings.json` hook; local SQLite; rewrites commands (host rules see the rewritten form) |
| Serena | 1-3 h (uvx, TS language server download, contexts, dashboard off, `.serena` ignore) | language-server updates; memory use; Windows process leaks | `.serena/` in each project; Python+Node processes; about 4-6k tokens of tool descriptions per session |
| Superpowers | 15 min | prompt drift on upgrade; extra turns per task | 3.2 KB per session start plus invoked skills; hook on every start/clear/compact |
| codex-plugin-cc | 30 min | broker bugs; stalled upstream | background broker processes |
| OpenCode | days (migration) | all | whole new host |

## 9. Reuse of frozen Agent Harness assets (no engine work)
| Asset | Use |
| --- | --- |
| Hidden acceptance tests and evaluators (Peephole P3B-1 39 tests; Cogic U4 11 tests) | Stage 1 acceptance only if new tasks are not available; they were seen by models in the AH-18 pilot, so prefer new backlog tasks |
| Defect-injection approach (`tests/python/mutation_check.py`, 25-defect validations) | Stage 0: injected-error cases for compressor retention; mutation of a filter to prove the retention check can fail |
| Usage accounting, UNKNOWN handling, per-class tokens | the PR record plus ccusage; same rules (never add an observed lower bound to a confirmed total) |
| Zero-token tool-list probe (stream `init` event) | confirms each arm's tool set before any run; caught the missing-shell defect |
| Tool-call access audit | rerun-able to check forbidden-path access in A/B/C logs; its limits (no isolation guarantee) stay documented |
| Failure types observed | shell tool missing without Git Bash; audit false positives from run-directory names; two runs with identical inputs whose first implementation call differed 2.6x (48,259 vs 126,811 tokens; model variance); cache-write cost of a fresh session; native tools (Vitest agent reporter) that make a tool unnecessary |
| Skills (`root-cause` installed; `visual-critique`, `design-research` on demand) | unchanged |

## 10. Recommendation
1. **Now, no install:** make context length visible per PR (peak context, share of responses above 400k) and test session hygiene on real PRs; it addresses 70-76 % of observed token volume and needs no new software.
2. **Stage 0 for Serena** on a copy of Cogic (needs approval): the only candidate aimed at a measured Cogic pattern (large-file navigation), with a realistic ceiling of about a quarter of tool-result volume and the single-giant-symbol limitation.
3. **Stage 0 for RTK** with the `rtk-oss` edition run on captured outputs only (needs approval to download a binary into a scratch folder): quick to answer; expected to be small for Vitest, possibly useful for `git`/install output.
4. Continue **ccusage** and the **Codex cross-review trial** as they are.
5. **Do not adopt:** OpenCode (replaces the host, unclear subscription terms, 833 open Windows issues), codex-plugin-cc (stalled, Windows hangs, adds nothing the native CLI lacks; keep only its adversarial-review prompt idea), Playwright CLI for Cogic (no Electron launcher; existing scripts work), Superpowers as a whole (interactive process that cannot be benchmarked under a fixed prompt, adds per-session text, no real defect it solves; its debugging/TDD skills may be read for ideas).
6. Upstream contribution: only as a by-product of a measured defect in a tool we keep; none is justified today.
