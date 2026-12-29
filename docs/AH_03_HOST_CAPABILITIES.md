# AH-03 Host Capability Investigation

**Observed 2026-12-29** on the development machine (Windows 11). Sources: local `--help` output of the installed CLIs, the `claude auth status` / `codex login status` status commands (no model call), and the official pages read in AH-01 and again here (Claude Code `headless`, `legal-and-compliance`, `costs`, `monitoring-usage`, Agent SDK `cost-tracking`; Codex `noninteractive` and `auth`). No credential file was read for its contents, and no credential value, account identifier, or personal path is recorded in this document.

| Host | Version observed | Executable on Windows |
| --- | --- | --- |
| Claude Code | 2.1.330 | native `.exe` |
| Codex CLI | codex-cli 0.177.4 | npm `.cmd` shim (needs special argument handling, see below) |

Labels: **LOCAL** = seen in local help/status output; **DOCS** = official documentation; **INFERRED**; **UNKNOWN** (not verified; never assumed supported).

## Capability matrix

| Capability | Claude Code | Codex CLI |
| --- | --- | --- |
| Non-interactive run | `-p/--print` (**LOCAL**, **DOCS**) | `codex exec` (**LOCAL**, **DOCS**) |
| Prompt from stdin | `-p` without a prompt argument reads stdin (**DOCS**: piping); *used by the adapter, not exercised live* | `codex exec ... -` reads stdin (**LOCAL** help text) |
| Structured output | `--output-format json` (single result) or `stream-json` (**LOCAL**) | `--json` JSONL events (**LOCAL**); `--output-schema` exists, not used |
| Session id | `session_id` in the result event (**DOCS**); `--session-id`, `--resume`, `--no-session-persistence` exist (**LOCAL**) | `thread_id` in `thread.started` (**DOCS** event list); `exec resume`, `--ephemeral` (**LOCAL**) |
| Model identification | `--model` (**LOCAL**); model names appear as `modelUsage` keys (**DOCS**); absent => UNKNOWN | `-m/--model` (**LOCAL**); the documented event example carries no model => UNKNOWN |
| Token usage | `usage` and `modelUsage` (**DOCS**), semantics documented; input excludes cache | `turn.completed.usage` with `input_tokens`, `cached_input_tokens`, `output_tokens`, `reasoning_output_tokens` (**DOCS** example); whether input includes cached is **INFERRED** only |
| Exit codes | Not documented in help; failures are signalled by `is_error`/`subtype` in the result (**DOCS**) | Not documented => treated as 0 / non-zero only (**UNKNOWN**) |
| Execution time limit | **No flag** (**LOCAL**). `--max-turns` is mentioned in action docs but is absent from local 2.1.330 help, so it is not used. `--max-budget-usd` exists but is described as API-call spend, so it is not relied on | **No flag** (**LOCAL**) |
| Cancellation | No CLI feature; the adapter kills the process tree | Same |
| Tool permission control | `--tools` (e.g. `""` for none), `--allowedTools`, `--disallowedTools`, `--permission-mode`, `--permission-prompts none` (**LOCAL**) | Only `--sandbox read-only | workspace-write | danger-full-access` (**LOCAL**); no per-tool list, so shell stays available inside the sandbox |
| Project/global config loading | `--setting-sources user,project,local`, `--strict-mcp-config`, `--disable-slash-commands`, `--bare` (**LOCAL**). In `-p`, project hooks and MCP servers load without a trust prompt unless restricted (**DOCS**). `--bare` skips hooks and CLAUDE.md but reads **only** `ANTHROPIC_API_KEY` or an API-key helper, never the subscription login (**LOCAL** help, **DOCS**), so it cannot be used here | `--ignore-user-config`, `--ignore-rules`, `--ephemeral`; `--trust` would persist project trust and is never passed (**LOCAL**). `--ignore-user-config` also skips user config such as Windows sandbox settings; whether that breaks the sandbox on this machine is **UNKNOWN** until a run |
| Subscription auth check | `claude auth status --json` returned `loggedIn: true`, `authMethod: claude.ai`, `apiProvider: firstParty` (**LOCAL**; identity fields deliberately not recorded) | `codex login status` returned `Logged in using ChatGPT` (**LOCAL**) |
| API-key path | Used by `--bare`, `ANTHROPIC_API_KEY`, Bedrock/Vertex variables; Agent SDK and products built on it must use API keys (**DOCS** compliance page) | API keys are "the right default for automation" per Codex docs (**DOCS**); `OPENAI_API_KEY`/`CODEX_API_KEY` switch billing |
| Plan-limit accounting of headless runs | **UNKNOWN** (not stated in the pages read) | **UNKNOWN** |
| Windows process model | Child may spawn grandchildren; the adapter uses `taskkill /T /F` | `.cmd` shim runs through `cmd.exe`, which re-parses arguments |

Environment observed (names and presence only): none of `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_OAUTH_TOKEN`, `OPENAI_API_KEY`, `CODEX_API_KEY`, `CLAUDE_CONFIG_DIR`, `CODEX_HOME` was set. The Claude user settings file contains no hooks and the Codex user config declares no MCP servers or hooks (booleans only were read).

## Decisions that follow from the matrix

1. **Subscription only.** Real adapters run a status command (no model call) before every execution and refuse (`BLOCKED`) unless the login is the subscription type: Claude `authMethod == claude.ai` on `firstParty`; Codex "Logged in using ChatGPT" without "API key". API-key execution is not implemented; `allow_api_key=True` is refused. `--bare` is never used because it is API-key only.
2. **No shell strings, no prompt in argv.** The prompt goes on stdin. This also removes the need to quote arbitrary text for the Windows `.cmd` shim; the remaining argument values (paths, model name) are rejected when the executable is a batch shim and they contain any of the characters percent, caret, ampersand, pipe, angle brackets, quotes, exclamation mark, semicolon, backtick, or control characters when the executable is a batch shim.
3. **Child environment is an allowlist.** API-key, token, cloud-credential, and base-URL variables are never passed, only reported by name when present in the parent. Config-dir variables that merely locate the user's own login are passed.
4. **Timeouts and cancellation are the adapter's job**, with whole-tree termination, because neither CLI offers them.
5. **Tool limits.** Claude: exact tool list. Codex: coarse sandbox; a role that needs a tool list the host cannot enforce is `UNSUPPORTED` unless the policy explicitly accepts the limitation (`host_limited_ok`), which is then visible in the policy.
6. **Isolation that cannot be forced is checked, not assumed.** `--setting-sources user` keeps project settings out, but user-level hooks still load; the Claude preflight blocks when the user settings declare hooks (unless explicitly accepted).
7. **Nothing in this table was exercised live.** Flags were verified to exist in help output and documentation, not by running a model. The pilot plan exists to close that gap.
