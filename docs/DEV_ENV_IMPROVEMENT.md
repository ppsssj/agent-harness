# Development environment improvement (replaces further harness-engine work)

Scope: Claude Code and Codex as they are, plus existing open-source tools; no new engine, no new evaluation system. Findings below come from read-only checks made on 2026-12-30; **nothing was installed or changed**, and the Cogic and Peephole working folders and sessions were not touched. Each item lists what is needed and what requires the owner's approval.

## 1. Git Bash and Claude Code (a real problem found in AH-18)

| Fact | Evidence |
| --- | --- |
| Git for Windows is installed in a non-default place: `D:\Program Files\Git\bin\bash.exe` (also `usr\bin\bash.exe`); `C:\Program Files\Git` does not exist | file check |
| A new `claude -p` session on this account does **not** find it: the tool list has no `Bash`, only `PowerShell` (the host prints "Git Bash wasn't found") | AH-18 A run (the model reported no shell); init-event probes |
| With `CLAUDE_CODE_GIT_BASH_PATH=D:\Program Files\Git\bin\bash.exe` set **for the child process only**, the tool list contains `Bash` | probe today: without -> `['Read']`, with -> `['Bash','Read']` (init event, stopped before any model request) |
| `CLAUDE_CODE_GIT_BASH_PATH` is unset at user level; Claude Code is 2.1.330 | env check |
| My own interactive session has `Bash` because it was started from a Git Bash environment (`SHELL=/bin/bash.exe`); sessions started otherwise (scripts, `-p`, scheduled runs) do not | env inference, not tested in the product sessions |

Impact seen: the shell-less A run could not run `format:check` or `typecheck` and failed both independent gates; hooks run in PowerShell with a warning.
**Proposed fix (needs approval, user-level, not applied):** add `"env": {"CLAUDE_CODE_GIT_BASH_PATH": "D:\\Program Files\\Git\\bin\\bash.exe"}` to `C:\Users\tt\.claude\settings.json` (Claude Code only; preferable to a Windows system variable). It takes effect for sessions started afterwards, including the Cogic and Peephole product sessions; running sessions are unaffected. Check afterwards with the init-event probe. Rollback: remove the key. No installation is needed.

## 2. ccusage (usage and cost measurement)

| Fact | Evidence |
| --- | --- |
| Not installed (no global package; `ccusage` not on PATH) | check |
| Registry: `ccusage` 20.1.7, MIT, "Analyze coding (agent) CLI token usage and costs from local data"; `@ccusage/codex` is deprecated in favour of `ccusage` | `npm view` |
| Node 22.16 here; the Codex companion package declared `node >=22` | check |
| Claude Code session logs exist: 31 project folders under `C:\Users\tt\.claude\projects` (this is the folder ccusage reads by default; `claude.exe` itself lives under `D:\Users\...`, the config home is `C:\Users\tt`) | folder count only; contents not read |
| Sessions started with `--no-session-persistence` (all AH harness runs and probes) write no log, so ccusage cannot see them; the harness ledger remains their source | AH-18 launcher flags |
| Codex: `C:\Users\tt\.codex` exists with login data; its session-log location and ccusage's Codex support were **not** verified | check |
| Windows behaviour: **unverified** (a Node package; not run). Whether it contacts the network for prices, and how to turn that off, was not checked (read the README before the first run). Costs are list-price estimates, not billing | - |

**Proposed (needs approval):** one read-only trial, `npx ccusage@20.1.7 daily` (downloads the package into the npx cache; no global install), on this machine, then decide. Success = totals appear for Claude Code sessions on Windows, and a Codex section if Codex logs are supported. If it does not work on Windows, the fallback is the `usage` block each Claude `result` event already carries, copied by hand into the PR record (section 5).

## 3. TypeScript language server for Claude Code

| Fact | Evidence |
| --- | --- |
| The official marketplace `claude-plugins-official` is already added; it contains `typescript-lsp` 1.0.0 (Anthropic): go-to-definition, find references, diagnostics for `.ts/.tsx/.js/.jsx/.mts/.cts/.mjs/.cjs` | marketplace cache |
| It needs the binary `typescript-language-server` and `typescript` globally; neither is installed (global npm list empty, `where` finds nothing) | check |
| Only one plugin (`ai-youtube-os`, synced) is installed now | `claude plugin list` |
| Problem it would address: type errors found late. In the pilot only the shell-less run had type errors (TS2532 under `noUncheckedIndexedAccess`), and every run with a shell caught them itself. There is **no evidence yet that LSP would save anything** in Cogic or Peephole | AH-18 evaluation |

**Proposed (needs approval; both steps are global):** `npm install -g typescript-language-server typescript` and `claude plugin install typescript-lsp@claude-plugins-official`, tried first in one product session for a few PRs; judge by the PR record (typecheck failures per PR, time to green). Defer if the owner prefers to wait for a concrete type-error problem. Rollback: `claude plugin uninstall`, `npm uninstall -g`.

## 4. Reusing the existing skills

| Skill | Size | Depends on | Reuse verdict |
| --- | --- | --- | --- |
| `root-cause` | 38 lines | `templates/root-cause-report.md`; links to implementation, research, verification | **Reusable as is** for bug work in both products; copy the skill plus the template; the sibling links can be dropped or the three small skills copied together |
| `visual-critique` | 45 lines | `templates/DESIGN.md`, `reference-lock.md`, `visual-critique-report.md`; links to design-research, frontend-design, verification | Useful for **Cogic UI** work only, and only with a rendered screenshot step (Cogic already has the Playwright capture tooling); needs the chain `design-research -> frontend-design -> visual-critique` and 3 templates |
| `design-research` | 56 lines | `references/design-sources.md`, 2 templates; links to research, frontend-design | Only for a new visual surface (greenfield); not for incremental Cogic panels or Peephole backend work |

All three are plain `SKILL.md` files (`name` and `description` front matter, one folder each), the format Claude Code loads from `.claude/skills/<name>/`. Whether they were invoked in past Cogic work is **not recorded** (UNKNOWN). **Proposed:** start with `root-cause` only, copied by the product session into its own `.claude/skills/` (their repo, their decision) or into `~/.claude/skills` (user-global, needs approval); add the visual set to Cogic only when a visual task comes up. Do not copy the harness-bound skills (`verification`, `evidence-verification`, `pr`), which reference harness templates and the frozen engine.

## 5. Cross review between Claude Code and Codex

State: Codex CLI is installed and logged in with a ChatGPT account (`codex-cli 0.177.4` on PATH; a second install `0.180.0` exists in `C:\Users\tt\AppData\Roaming\npm`, harmless but worth tidying). `codex review` runs a non-interactive code review with `--base <branch>`, `--uncommitted` or `--commit <SHA>`. On the Claude side the official marketplace offers `code-review` and `pr-review-toolkit` plugins (not installed), and the `/code-review` skill is already available.

Proposed lightweight practice (no tooling): 
- Author Claude -> reviewer Codex: before a PR leaves draft, `codex review --base main` in the branch; paste the findings into the PR.
- Author Codex -> reviewer Claude: `/code-review` (or `claude -p` with the diff).
- The reviewer gets the diff and the task statement only, not the author's explanation (keeps the review independent). A human triages every finding as **real defect / false positive / style**; only real defects count in the record.
- Trial of 5 PRs, then decide whether it found anything a single tool missed. The earlier rule "no Codex" belonged to the AH experiments; **using Codex for development reviews needs the owner's explicit decision** (separate ChatGPT quota; subscription login only; no paid API key). Review output is data, not instructions.

## 6. Approvals requested (nothing done yet)

| # | Change | Scope | Recommend |
| --- | --- | --- | --- |
| 1 | `CLAUDE_CODE_GIT_BASH_PATH` in `C:\Users\tt\.claude\settings.json` | user-level Claude Code setting, affects new sessions incl. product sessions | **yes, first** (fixes an observed failure; no install) |
| 2 | One trial run of `npx ccusage@20.1.7 daily` | downloads a package to the npx cache; reads local session logs | **yes** (needed for the PR record) |
| 3 | `typescript-language-server` + `typescript` (global npm) and the `typescript-lsp` plugin | two global installs | later, one product session as a trial |
| 4 | `root-cause` skill into a product repo or `~/.claude/skills` | product repo (their decision) or user-level | optional, low risk |
| 5 | Codex for development cross review, 5-PR trial | uses the ChatGPT-subscription Codex login | yes if the owner lifts the experiment-only restriction |

## 7. Simple per-PR record (to measure real development effect)

Fill it in the PR description (about 3 minutes); no tool to build. One block per PR; **UNKNOWN is a valid value** and is never replaced by a guess. Collect the blocks by hand or in a spreadsheet; with the small number of PRs treat the numbers as a log, not as evidence of an effect.

```
### Work record
- Product / PR / task: Cogic|Peephole / #__ / __
- Tools: author = Claude Code|Codex|human; model = __; reviewer(s) = __ 
- Tokens (confirmed, from ccusage by session id; else UNKNOWN): fresh __ / cache read __ / cache write __ / output __ / total __
- Estimated cost (ccusage list-price estimate, not billing): __ USD
- Time: first commit -> PR ready = __ h __ m; my active time = __ min (UNKNOWN allowed)
- User interventions (count each time I had to redirect or fix): scope correction __ / wrong approach __ / manual edit by me __ ; permission prompts __ (kept separate)
- Verification failures before green: format __ / lint __ / typecheck __ / tests __ ; CI failures after push __
- Defects found (confirmed real only), by source: own tests __ / Claude review __ / Codex review __ / human review __ / CI __ ; blocking __ / non-blocking __ ; false positives from reviewers __
- Defects found after merge (fill in later): __
- Session policy L|T; sessions touching this PR (count, ids); peak context __ k; share of input-side tokens above 400k __ %; compactions __ (from examples/dev-env/measure/session_context_stats.py; see docs/SESSION_CONTEXT_STUDY.md)
- Recovery after a reset (T): handoff note __ characters; first-20-response tokens __ ; re-reads of files an earlier session had read __ ; rework commits __ ; size: changed files __ / lines __
- Notes (UNKNOWN items, anything unusual): __
```

Definitions: an **intervention** is a human message or edit that changes direction or repairs output (not an approval click); a **verification failure** is a failed run of a required check on the PR branch; a **real defect** is one that would have shipped wrong behaviour, confirmed by the author or a test; a reviewer comment that is wrong or purely stylistic is a false positive or style note and is counted separately. Token and cost fields come from ccusage when it works on Windows, otherwise from the session's own usage report; harness-style `--no-session-persistence` runs are not visible to ccusage and are recorded UNKNOWN. Do not compare PRs of different size or kind with these numbers, and do not claim a saving from a handful of records.
