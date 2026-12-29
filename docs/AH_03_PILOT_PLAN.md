# AH-03 Real-Output Compatibility Pilot Plan

**Status: EXECUTED once per host on 2026-12-29 after the user's instruction to run exactly this scope; results are in [AH_03_PILOT_RESULTS.md](AH_03_PILOT_RESULTS.md).** Text below is the plan as written before the run. Any further real call needs a new approval.

## Purpose

Run each host once, minimally, to learn whether the real structured output matches the synthetic fixtures used by the AH-02 normalizer and the AH-03 adapters: field names, token fields, session id, model identification, exit code behaviour, and the effect of the isolation flags. It measures compatibility, not productivity or cost savings.

## Preconditions (checked on 2026-12-29 without any model call)

| Check | Claude Code 2.1.330 | Codex CLI 0.177.4 |
| --- | --- | --- |
| Subscription login | `claude.ai` / `firstParty` | ChatGPT login |
| API-key variables in the environment | none | none |
| User-level hooks | none in the user settings file | none declared in the user config |
| Adapter preflight (`ok`) | true | true |
| Dry-run plan available | `host plan` | `host plan` |

If any of these changes before the run, the adapter returns `BLOCKED` and nothing starts.

## Isolation

- Working directory: a fresh empty temporary directory created for the run and deleted afterwards (`--isolated-temp`). No repository, no hooks, no project settings, no `CLAUDE.md` in it.
- Claude: `--tools ""` (no tools), `--setting-sources user`, `--strict-mcp-config` (no MCP servers), `--disable-slash-commands` (no skills), `--permission-prompts none`, `--no-session-persistence`.
- Codex: `--sandbox read-only`, `--ignore-user-config`, `--ignore-rules`, `--ephemeral`, `--skip-git-repo-check`, working root = the temp directory. Codex cannot disable its shell tool; the sandbox is read-only and the prompt asks for no tool use. This residual capability is accepted explicitly (`host_limited_ok`).
- No API key, no `--bare`, no `--dangerously-*`, no `--trust`, no cloud flags.

## Exact commands (to be approved)

Prompt (identical for both): `Reply with exactly the single word: PONG`

```text
AH_ALLOW_REAL_HOST_EXECUTION=1 python tools/ah.py host run --host claude --isolated-temp --no-tools \
  --prompt "Reply with exactly the single word: PONG" --timeout 60 \
  --task-id pilot-claude --run-id pilot-1 --approval-id <APPROVAL_ID> --log-root <DIR_OUTSIDE_REPO> --report json

AH_ALLOW_REAL_HOST_EXECUTION=1 python tools/ah.py host run --host codex --isolated-temp --no-tools \
  --prompt "Reply with exactly the single word: PONG" --timeout 60 \
  --task-id pilot-codex --run-id pilot-1 --approval-id <APPROVAL_ID> --log-root <DIR_OUTSIDE_REPO> --report json
```

Resulting host argv (from `host plan`, prompt on stdin, `<TEMP_DIR>` is the isolated directory):

```text
claude -p --output-format json --tools "" --no-session-persistence --setting-sources user --strict-mcp-config --disable-slash-commands --permission-prompts none
codex exec --json --ephemeral --ignore-user-config --ignore-rules --skip-git-repo-check --sandbox read-only -C <TEMP_DIR> -
```

Limits: one invocation per host, 60-second wall limit enforced by the adapter (process tree killed on expiry), no retry of any kind, output capped at 8 MiB, secrets redacted from logs.

## Authentication and expected subscription usage

- Both runs use the user's existing subscription login through the unmodified CLIs. Anthropic's compliance page states that signing in the unmodified Claude Code binary with one's own subscription is not restricted; it also says developers building products on the Agent SDK should use API keys, which this pilot does not do.
- **Expected usage: UNKNOWN.** Two short requests, but the hosts add their own system prompts and instruction files to each request; the size cannot be known beforehand, and how headless runs count toward plan limits is not documented in the pages read. No API charge is expected because no API key is used; this is an inference from the login type, not something the CLIs report. If a plan limit is hit, the run fails and is not retried.

## Known risks

- Codex `--ignore-user-config` also skips user configuration such as Windows sandbox settings; the run may fail on this machine. A failure is a finding, not something to work around by relaxing isolation.
- Claude `--tools ""` is documented in help as "none"; behaviour with a stdin prompt has not been exercised.
- The Codex Windows shim is a `.cmd` file; argument safety is enforced by the adapter, but the end-to-end behaviour is untested.
- Real output may carry fields the synthetic fixtures lack, or omit ones they have (for example no model for Codex).

## After approval: capturing fixtures

1. Run both commands once; keep `host-result.json`, `stdout.log`, `stderr.log` for each (logs are already redacted for token-like strings).
2. Create sanitized minimal fixtures under `examples/ah03/real/`: remove model text and any account, path, or host identifiers; replace session/thread ids with `SANITIZED-1`; keep field names, nesting, and numeric usage values exactly. Do not commit unredacted output. Review the diff by hand before committing.
3. Normalize each sanitized file with `telemetry normalize` and compare with the AH-02 synthetic fixtures. Record: fields present in real output but unknown to the normalizer; fields the normalizer expects but real output lacks; whether `modelUsage`/model name, `session_id`/`thread_id`, and `duration_ms` appear; whether Codex `input_tokens` is at least `cached_input_tokens` (consistent with the inferred inclusion).
4. Token semantics that the documentation does not confirm stay `INFERRED`/`UNKNOWN`. A value is never promoted to `MEASURED` or "documented" because it looks plausible in one run.
5. Update `docs/AH_03_VERIFICATION.md` with the observed differences; do not claim compatibility beyond what two single runs show.

## Approval request (to send when ready)

> Approve running the two commands above once each (no retries, 60 s limit, subscription login only, isolated empty directory, expected usage unknown), and keeping sanitized minimal fixtures from the results? Approval ID to record: `<APPROVAL_ID>`.
