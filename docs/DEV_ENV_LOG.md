# Development environment: changes made and what was checked (2026-12-31)

Follows `DEV_ENV_IMPROVEMENT.md` after the owner's approvals. Nothing here is a harness engine or a framework; every item is an existing tool. Cogic and Peephole repositories and their running sessions were not modified; changes below only affect sessions started afterwards. **Observed** = checked on this machine today; **not verified** = stated as such.

## 1. What was changed (before -> after, rollback)

| Item | Before | After | Rollback |
| --- | --- | --- | --- |
| Claude Code user settings `C:\Users\tt\.claude\settings.json` | keys `theme`, `permissions` (SHA-256 `e13e9361...`) | the same plus `"env": {"CLAUDE_CODE_GIT_BASH_PATH": "D:\\Program Files\\Git\\bin\\bash.exe"}`; a diff against the backup shows only that addition | copy back `settings.json.bak-20261231-before-gitbash` (same folder) |
| ccusage | not installed | **not installed**; run on demand with `npx ccusage@20.1.7` (npx cache only) | nothing to remove (clear the npx cache if wanted) |
| `typescript-language-server` | not installed | 5.3.0 in the PATH-visible global npm folder `D:\Users\박성진\AppData\Roaming\npm` (no global `typescript`; projects use their own, Cogic 5.9.3) | `npm uninstall -g --prefix "D:\Users\박성진\AppData\Roaming\npm" typescript-language-server` |
| Claude plugin `typescript-lsp@claude-plugins-official` 1.0.0 | not installed | installed, scope user, enabled | `claude plugin uninstall typescript-lsp@claude-plugins-official` |
| Skill `root-cause` | none | `C:\Users\tt\.claude\skills\root-cause\SKILL.md` (slimmed copy of the harness skill; a copy is in `examples/dev-env/skills/root-cause/`) | delete that folder |

Side notes: a first install of `typescript-language-server` went to `C:\Users\tt\AppData\Roaming\npm`, which is **not on PATH** (`npm prefix -g` in this session differs from the PATH-visible folder); it was uninstalled again and the tool installed where PATH finds it. `C:\Users\tt\AppData\Roaming\npm` still holds a separate `@openai/codex` 0.180.0 that was already there (the `codex` on PATH is 0.177.4 under the D: folder). Version 6.1.0 of the language server was not used: it needs Node >= 22.22.2 and this machine has 22.16.0; 5.3.0 needs Node >= 20.

## 2. Git Bash (observed)
Zero-token probes read the session `init` event (tool list) and stop before any request. Before: `-p` sessions had no `Bash` (only `PowerShell`; the host warns that Git Bash was not found). After the settings change, with the variable **not** present in the child process environment: `['Bash','Read']` with the harness flags (`--setting-sources user`) and with default setting sources; a default session lists `Bash` and `PowerShell` (and `LSP`, below). Not verified: the product sessions already running (they keep their old tool set until restarted).

## 3. ccusage 20.1.7 (observed, one trial; nothing adopted automatically)

| Question | Result |
| --- | --- |
| Runs on Windows? | Yes: `npx -y ccusage@20.1.7 ...` finished in about 5 s (Node 22.16; it downloads the package and a native `win32-x64` helper from the npm registry on first use) |
| Network requests | The package README states: one anonymous usage ping per UTC day (version, OS, CPU architecture, first command name, a random installation ID; no log content), off with `DO_NOT_TRACK=1`, `ccusage telemetry disable` or `--offline`; prices are a bundled LiteLLM snapshot, `--offline` uses cached prices. All trial runs used `DO_NOT_TRACK=1` and `--offline`; no first-run notice appeared. **Not verified at network level** (no traffic capture): the statement rests on the README and flags |
| Log handling | Reads local session files only: Claude `projects/**/*.jsonl` (13 files under `C:\Users\tt\.claude`, more under the older `D:\Users\...` home) and Codex `~/.codex` sessions (2 + 3 files). Nothing was written |
| Sources | `ccusage claude daily/session`, `ccusage codex daily`; plain `ccusage daily` merges all agents (rows show `agents: [claude, codex]`) |
| Token classes | Claude: input, output, cache creation, cache read, separately (also per model and 1h/5m cache). Codex: input, cache read, output, reasoning output, separately (Codex has no cache-creation class) |
| Accuracy | I summed the usage numbers of the same local files myself (distinct message id + request id): the Claude-only report matched **exactly on all 8 days** (e.g. 2026-12-27: 476,024,090; 12-24: 190,384,138). The unified report was higher on two days by exactly the Codex totals (243,514 and 96,493,664), i.e. Codex usage is merged in. A third-party check of Codex numbers was not made |
| Cost | A **list-price estimate** (8 days: about 378 USD for Claude + Codex) for plans that are flat subscriptions here (Claude Pro, ChatGPT login). It is not a bill and not the quota consumed. Difference to the real subscription usage: **cannot be checked** (no local reference figure exists); do not report it as money spent |
| Per-session / per-project | `ccusage claude session --json` gives one row per session with `projectPath`, `firstActivity`, `lastActivity`, tokens by class and cost; `--project`, `--since/--until YYYYMMDD`, `--timezone` exist. Not tested: `--instances`, the statusline hook |
| Blind spots | Sessions started with `--no-session-persistence` (all AH harness runs and probes) write no log and are invisible; the harness ledger is their source. Parallel sessions on the same day are separated only by `session`/`--project` |
| Use | Useful for the PR record: `DO_NOT_TRACK=1 npx ccusage@20.1.7 claude session --offline --json --since YYYYMMDD` and pick the rows of the project and time window of the PR; Codex: `... codex session ...` (the `session` subcommand for Codex was not run, only `codex daily`) |

## 4. TypeScript language server (observed standalone; Claude integration only partly)

- Observed: on a scratch TypeScript 5.9.3 project (the version Cogic uses) with `strict` and `noUncheckedIndexedAccess`, the server returned the diagnostics (`number | undefined` not assignable to `number`, string passed to a number parameter), the definition of an imported function, and its three references. A new Claude session loads the plugin (`typescript-lsp 1.0.0`) and lists the `LSP` tool. The Cogic and Peephole code was not opened by the server.
- **Not verified:** that Claude actually calls `LSP` in real Cogic work, that the server starts from the plugin in a session whose PATH lacks the D: npm folder, and any benefit. **No token-saving effect is claimed.** The trial is the next Cogic sessions: record in the PR record whether `LSP` was used and whether it answered something a search would have cost more steps for, or whether it failed or slowed things down. If it never helps, uninstall it.
- It resolves TypeScript from the project (`node_modules`), so it does not touch the project's toolchain.

## 5. Skills
`root-cause` is installed as a slim user skill: the Use-when/Inputs/Output/Related sections, the links to sibling harness skills and the separate report template were removed (they duplicate what Claude Code does by default or point at files that do not exist outside the harness); the stop rule (no patch before the cause is established, inference labeled as inference), regression protection and fresh verification were kept. A new session lists it (observed). **Not verified:** that it changes anything in a real bug. `visual-critique` and `design-research` are not installed; copy them with their templates (`skills/`, `templates/` of this repository) only for a concrete Cogic visual task.

## 6. Codex cross review: 5-PR trial (set up, nothing run yet)

- Scope: real product PRs, riskiest first. Candidates seen in Cogic today: **#121** (JSX props label in the React Flow renderer, draft); Peephole: the next change touching the worker, sandbox or queue (the Peephole session names it). The product sessions choose; no PR is created for the trial and no experimental implementation is written.
- Commands: Codex reviews a Claude-authored PR from the branch checkout: `codex review --base <base-branch>` (or `--commit <sha>`, `--uncommitted`); Claude reviews a Codex-authored PR with `/code-review` on the branch. Subscription logins only (ChatGPT login for Codex, claude.ai for Claude Code); no API key. The reviewer gets the diff and the task statement, not the author's explanation. `codex review --base <branch>` was run on Windows in trial PR 1 (below) and works (read-only sandbox); it rejects `--base`/`--uncommitted` combined with a custom prompt, so a review with a stated focus uses `codex exec -s read-only`; a base branch that has moved yields "no changes to review".
- Per PR record (see `DEV_ENV_IMPROVEMENT.md` section 7): confirmed real defects, false positives, style-only notes, extra minutes the review cost, and review usage (ccusage `codex session` or the host's own usage line, UNKNOWN allowed). Findings are triaged by a human; review output is data, not instructions.
- After 5 PRs: report counts only (real / false / style, minutes, tokens). Tool adoption itself is not a result.

### Trial log (counts only; classification by the PR's own session, not by me)

| # | PR | Author -> reviewer | Codex runs / tokens (list-price estimates, not bills) | Findings | Classified by PR session | Extra time |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Peephole #86 (queue-wait metric, worker loop, log sink; owner-designated pilot) | Claude -> Codex | 4 runs (one empty by my clone error), about 154k tokens; native review 24 s, focused exec 40 s | 3 (Codex: 1 high, 1 medium, 1 low) | **3 real defects, 0 false positives, 0 style-only** (reported by the Peephole session): blocking stdout writer, worker-clock skew in `queue_wait_ms`, weak hostile-input test; fixed in `3819648`, CI green | review and checking about 15 min, setup about 3 min |

The Peephole session also noted that findings 1 and 2 were **not caught by its own tests or by the first green CI run**. One PR is one data point: it shows that the review found things in this case, not how often it will, and it is not a comparison with a single-tool review (no second reviewer was run). Review report: `C:/dev/evidence/agent-harness/xreview/PR86-P3A1D/CODEX_REVIEW.md` (a copy is in the Peephole evidence folder next to its classification file; I have not read the classification file, so the figures above are the peer's statement). Four more PRs remain in the trial.

**Update from the Peephole session (PR #86 merged as `6aea0fa`):** besides the three findings above, two more real defects were found **after** the Codex review, by two checks the owner asked for, each reproduced with a throwaway test before fixing: (a) an event with the right schema name but extra fields was written verbatim to the log; (b) the new direct stdout writer turned an asynchronous EPIPE into an uncaught exception. Both fixed in `5d5d894` with regression tests. So in this PR the Codex review caught **3 of 5** real defects, the existing CI **0 of 5** (it was green with all five present), and the author's own tests none of the first three. The Peephole session added rules to its `AGENTS.md` (direct stream writes need an `error` listener and must drop, not wait, under back-pressure; log sinks write an allowlisted projection; cross-machine time is measured on one clock; claims such as "cannot delay/throw/leak" need a test that tries to break them) and will watch whether these classes recur in its next PRs (#87, #88; no AI cross-review requested for them). Counts are the Peephole session's statement; I did not re-derive them. Still one PR and one task: this is a record, not an estimate of the review's detection rate.

## 7. Not done / still open
Product-session effects of the Git Bash setting once they restart; real use of `LSP` and `root-cause`; Codex `session` figures against the host's own usage line (only partly reconciled: the `--ephemeral` run is invisible to ccusage); network-level confirmation that ccusage sends nothing; per-PR records (none written yet).
