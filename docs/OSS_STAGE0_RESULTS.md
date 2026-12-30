# Stage 0 results: Serena 2.1.0 and RTK 1.4.0 (`rtk-oss`), session-context record

Scope as approved: deterministic checks only, no model call, Cogic and Peephole product code not modified, no fork, no hook, no global change, no A/B/C model experiment. Everything below was measured on this PC on 2026-12-31. **Unmeasured items are marked.** Raw outputs (they contain product source text) are kept outside the repository in `C:\dev\evidence\agent-harness\AH19-stage0\` with `SHA256SUMS.txt`; the scripts and number-only summaries are in `examples/dev-env/stage0/`.

## 0. Environment, state changes and clean-up
| Item | Fact |
| --- | --- |
| Cogic copy | `git clone --no-local` of `C:\dev\Cogic` at `d49af85` into `C:\dev\harness-runs\serena-s0\cogic`; `npm ci --ignore-scripts` in the root and `webview-ui`; the product repository was only read (`git status` clean before and after) |
| Peephole copy | the existing PR #86 clone `C:\dev\harness-runs\xreview-pr86` (temporary test/source files created and removed there; `git status` clean after) |
| Serena | `serena-agent==2.1.0`, `mcp 2.2.0`, `uv 0.9.9` with a **uv-managed Python 3.12.12** installed under the scratch folder; `SERENA_HOME`, uv cache and the Python install were all redirected to the scratch folder; `.serena/` exists only in the Cogic copy (`read_only: true`); dashboard and browser opening disabled; `~/.serena` was **not** created; telemetry: none seen (token counting is a local character count) |
| RTK | v1.4.0 `rtk-oss-x86_64-pc-windows-msvc.zip`, SHA-256 checked against the release `checksums.txt` (match), run only from the scratch folder; `RTK_DB_PATH`, `RTK_RECALL_DB`, `RTK_CONFIG_DIR` redirected (both databases stayed in the scratch `state` folder); telemetry off; `rtk init` never run, no hook, `settings.json` has no `hooks` key |
| One global side effect | RTK writes a zero-byte marker `.hook_warn_last` into `%LOCALAPPDATA%\rtk` (the "no hook installed" warning throttle) even with the overrides. The folder did not exist before; it was **deleted** after each use and is absent now |
| Not cleaned on purpose | the scratch folders and the uv cache (about 190 MB) under `C:\dev\harness-runs\` stay for reproduction |
| Windows blocker found | `uv run --with ...` on the default Python (in the Korean user path `D:\Users\...`) fails at start-up with `UnicodeDecodeError: 'cp949'` while reading a `.pth` file (`PYTHONUTF8=1` did not help); an ASCII-path managed Python works. Setting up Serena on this PC needs that workaround; it is a Python/uv-on-cp949 matter, not a Serena defect |

## 1. Session context (item 1)
Done and recorded in `SESSION_CONTEXT_STUDY.md` (PR record fields, `session_context_stats.py`, L/T comparison with recovery cost, decision and stop rules). Retrospective: Cogic's marathon session 1,960 responses, 5 compactions, peak 967k, 78 % of tokens above 400k context; Peephole's 805 responses, 3 compactions, peak 966k, 76 %.

## 2. Serena stage 0 (read-only, Cogic copy, 20 scripted lookups in the five large files)
Method: ground truth from the TypeScript compiler API; the same 20 lookups were run through Serena (both agent interfaces) and through two baselines: (a) `grep` + the exact line range read (an oracle: it assumes the agent already knows the range, which favours the baseline) and (b) the installed `typescript-language-server` (what the Claude Code LSP plugin uses; the outline rendered compactly by me, **so the byte figures depend on my rendering**) + the same oracle range. Queries: 5 file overviews (depth 1), 4 top-level bodies (one is the 230 KB `CanvasPane`), 7 nested-symbol bodies, 4 reference searches.

| Category (n) | Serena bytes | LSP outline + range | grep + range | Accuracy found |
| --- | --- | --- | --- | --- |
| Overview (5) | 10,734 | 62,252 | 123,508 | all top-level symbols found (100 %); but only part of depth 1, see below |
| Top-level body (4) | 11,925 (3 normal: 11,708) | 289,228 (3 normal: 47,551) | 241,741 (3 normal: 11,337) | 3 of 3 bodies complete; the 230 KB `CanvasPane` returned a 217-byte size-limit notice (the symbol alone is larger than the answer limit) |
| Nested body (7) | 101,632 | 175,839 | 100,035 | 7 of 7 complete (the body starts after the `const ` keyword; sampled lines 91-100 % found by text, the rest is that keyword); two of them are inside `useEffect` callbacks and are **not** addressable as `CanvasPane/snapshot` (they work by plain name `snapshot`) |
| References (4) | 36,575 | 3,298 | 11,620 | 3 of 4 correct (comment-only mentions in `depth.ts` and a test are rightly excluded); `ObstacleIndex` found 4 of the 6 real referencing files: it **missed the two in the other tsconfig project** (`webview-ui/...`) |
| Total (20) | 160,866 | 530,617 | 476,904 | 18 of 20 correct |
Excluding the giant symbol (19 queries): Serena 160,649; LSP route 288,940 (Serena 44 % smaller); grep route 246,500 (Serena 35 % smaller). **Bodies and references alone** (16 queries): Serena 150,132 against grep 122,992 (Serena **22 % larger**): the body itself dominates and Serena returns more context around references than grep lists.
Other measurements: server start 3.3-3.6 s; first call 1.0 s (language server start, cold), later calls about 0.1 s; reference searches 0.4-7.6 s (cold) / 0.4-4.9 s (warm); resident memory of the whole tree 1.1-1.6 GB, of which Node (the TypeScript server Serena starts for itself) 0.8-1.3 GB. Baseline memory and duplicate cost when the Claude LSP plugin runs another server: **UNMEASURED**.
Interfaces: the 2.1.0 default exposes **2 tools** (a Python REPL tool plus `initial_instructions`): 3.9 KB of tool list plus 8.2 KB of instructions per session (about 3k tokens); `--agent-interface tools` exposes 9 tools in the `claude-code` context (11.1 KB, about 2.8k tokens). The returned bytes were identical per query in both interfaces.
**What overview misses (important for Cogic):** for function components Serena's depth-1 overview shows methods and functions fully (class `GraphScene` 88 of 88 methods) but only 12 of 189 `constant`-kind children of `CanvasPane` and 1 of 360 in `App`. In React components the logic sits in `const x = () => ...` and hook calls, which the overview omits; they can be found only by name. Reference search stops at the tsconfig project border.

**Verdict against the gate fixed in advance** (at least 50 % fewer bytes than the best baseline and at least 19 of 20 correct): **not passed**: 35 % fewer bytes without the giant case (66 % with it, which is not a real saving: nobody reads 230 KB), and 18 of 20 correct. Value found and its limit: overview and locating for class-based files (83-91 % fewer bytes than the outline baselines), name-based nested lookup. No saving on bodies, and the baselines were generous (oracle ranges).

Tuning candidates from this (none started):
| # | Level | Idea | Evidence | Expected effect | How to validate |
| --- | --- | --- | --- | --- | --- |
| S1 | L1 config | use Serena only for class-based or analyzer files (`scene.ts`, `CodeGraphPanel.ts`, `analyze.ts`), not for function components; dashboard off, own `SERENA_HOME`, read-only project | measured overview recall 88/88 for classes vs 12/189 for components | small; only the overview step | Stage 0 repeat on 5 more class files (no AI) |
| S2 | L3 source | overview option to include function-valued constants at depth 1 | 189 `constant` children in `CanvasPane`, 12 shown | would make overview usable for components; output grows (est. several KB per file, **estimate**) | Stage 0: recall of function-valued constants (12/189 now) and bytes added; then Stage 1 only if recall reaches 90 % |
| S3 | L3 source | reference search across tsconfig projects | `ObstacleIndex` 4 of 6 files | recall only, not bytes | Stage 0 on 10 symbols that cross `src` and `webview-ui` |
No upstream contribution is justified yet: S2/S3 would be a feature and a defect report with data, to be written only if Serena stays in use; its TypeScript edit tools were not exercised (read-only) and known corruption issues (#2357, #2372) remain a reason not to use them.

## 3. RTK stage 0 (`rtk-oss` 1.4.0, no hook; `rtk rewrite` shows what the hook would run)
Native = what the command prints inside Claude Code (Vitest already uses its agent reporter there). Retention = injected facts that must survive (assertion text, file:line, rule ids, every marker, commit subjects and hashes, ...). Exit codes were equal in every case.

| Case | Hook rewrite | Native B | RTK B | Change | Retention native / RTK | Decision by the rule fixed in advance (at least 40 % smaller and 100 % retention) |
| --- | --- | --- | --- | --- | --- | --- |
| Vitest, 3,374 passing | `rtk vitest` | 260 | 35 | -87 % (56 tokens) | 1/1, 1/1 | passes, trivial gain |
| Vitest, 3 failing | `rtk vitest <file>` | 2,020 | 661 | -67 % | 9/9, 9/9 | passes; drops the unified diff block and the code frame, keeps message, location and counts |
| Vitest, 12 failing | same | 6,489 | 967 | -85 % | 12/12, **5/12** | **fails**: details of 5, then "+7 more failures" with a `rtk recall` pointer (recoverable by one more call) |
| `tsc`, 3 errors | `rtk tsc --noEmit` | 462 | 530 | **+15 %** | 6/6, 6/6 | excluded (larger) |
| ESLint, 4 errors | `rtk lint <file>` | 504 | 329 | -35 % | 5/5, **4/5** | **fails**: rule counts only, no line numbers or messages |
| Prettier check | `rtk prettier --check` | 135 | 135 | 0 | 1/1, 1/1 | excluded |
| `git diff` of the 10-file PR | `rtk git diff` | 31,116 | 26,049 | -16 % | 70/70, 70/70 | excluded (under 40 %) |
| `git log -20` | `rtk git log -20` | 31,565 | 6,539 | -79 % | 40/40, 40/40 | passes; but native `git log -20 --oneline` is 1,735 B, 3.8 times smaller than RTK's output |
| `git status` (5 changes) | `rtk git status` | 293 | 135 | -54 % | 5/5, 5/5 | passes, 158 bytes |
| **`npm test`** | **not rewritten** (exit 1) | 297 | - | - | - | **the form Peephole agents run is outside the hook** |
| `npm run -s typecheck` | `rtk npm run -s typecheck` | 521 | 520 | 0 | 2/2, 2/2 | excluded |
| `grep -rn` / `cat` / `head` (Cogic) | `rtk grep` / `rtk read` | 2,132 / 53,007 / 6,402 | identical | 0 | all lines kept | no gain (no compression applied) |
Two cases (all-passing Vitest run, `npm test`) were first measured by mistake with my temporary failing tests present; they were re-run clean and only the clean figures are used.
**Upper bound on real work** (applying the measured ratios to every Bash tool result in the Cogic/Peephole logs, assuming the hook rewrites every matching command): **2.4 %** (Cogic) and **6.1 %** (Peephole) of all tool-result characters; almost all from `git log` (the classes that dominate Cogic, `grep`/`sed`/`cat`, gain nothing). The hook sees only the Bash tool.
Findings that bear on adoption: the hook rewrite uses exit code 3 ("ask"), and RTK's own open issue #4644 (security label) says host `ask` rules are then evaluated on the rewritten command; `rtk gain` counts Vitest savings against the JSON report RTK itself requests (#5643), so its savings counter is not usable as evidence; the Vitest text fallback loses assertions (#5652, not exercised here because the JSON path worked).
**Verdict: do not adopt RTK.** Native Vitest agent mode already gives 65-500 tokens; the one clear win (`git log`) is obtained for free with `--oneline`/`-n`; the commands that dominate real sessions are not reduced. No tuning candidate is proposed: the Vitest defects (#5652/#5643) concern a feature we would not use, so a contribution would be effort for others, not for us.

## 4. What this changes in the plan
| Candidate | Decision now | Reason in one line |
| --- | --- | --- |
| RTK | stop (no Stage 1) | gate failed on retention and size; upper bound 2-6 % of tool-result characters |
| Serena | stop at Stage 0 unless S2/S3 are wanted; no Stage 1 now | gate failed; the useful part (class-file overview) is small; function-component overview is the gap |
| Session length (L/T policy) | continue as observation in real PRs | the dominant lever; free |
| Native Vitest agent mode, `git log --oneline`, `git diff --stat` | keep as habit/config | measured, free |
Cost of the only remaining optional step (if the owner wants S2/S3 tested): a local patch of Serena (0.5-1 day, estimate), Stage 0 repeat (no AI, 1-2 hours), and only if recall reaches 90 %, Stage 1 of 9 runs (1 task x 3 arms x 3 runs, cap 300k input-side tokens each = at most 2.7 M, about 4-6 hours). Not recommended before the session-context observation shows whether navigation cost matters at all.

## 5. Limits
One repository snapshot each (Cogic `d49af85`, Peephole PR #86 head); 20 lookups chosen from the five largest files; baselines use oracle ranges and my compact LSP rendering; RTK was run without the hook, so a real session's command mix may differ; the log-based upper bound comes from two marathon sessions per product; token and cost effects of any of this on real tasks are **not measured** (no model calls were made).
