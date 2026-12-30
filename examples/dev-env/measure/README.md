# Deterministic measurements used in docs/OSS_HARNESS_SURVEY.md (no AI calls)

- `tool_profile.py`: tool-result volume per tool and project from the local Claude Code session logs (names and lengths only; no content is printed).
- `ctx_profile.py`: context size per model response and the share of input-side tokens by context bucket.
- `bigfile_usage.py`: share of Cogic tool-result characters that came from the seven largest source files.
- `outline_bench.js`: symbol-size structure of those files via the TypeScript compiler API (uses Cogic's own `node_modules/typescript`; read-only).

They contain machine-specific paths (`C:/Users/tt/.claude/projects`, `D:/Users/...`, `C:/dev/Cogic`); edit the constants to rerun. Vitest/command output sizes were measured with plain shell commands in a throwaway clone (see the survey).
