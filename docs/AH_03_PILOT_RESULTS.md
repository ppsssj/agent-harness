# AH-03 Pilot Results (one real run per host)

**Executed 2026-12-29** under the scope the plan in [AH_03_PILOT_PLAN.md](AH_03_PILOT_PLAN.md) asked to approve: Claude Code once, Codex once, prompt `Reply with exactly the single word: PONG`, 60-second limit, zero retries, the existing subscription login only, no API key, an empty temporary working directory deleted afterwards, no tools requested. Run through `tools/ah.py host run` (the AH-03 adapters), approval id `user-approved-pilot-ah03`. No other model call was made in this phase. **Two runs are two data points**: they show which fields exist, not how other runs behave.

Hosts: Claude Code 2.1.330, codex-cli 0.177.4. Both preflights passed (subscription login, no API-key variables, no user-level hooks), so nothing was `BLOCKED`.

## Observed results

| | Claude Code | Codex CLI |
| --- | --- | --- |
| Adapter `executionStatus` | `SUCCEEDED` | `SUCCEEDED` |
| Process exit code | 0 | 0 |
| Wall time measured by the adapter | 2.7 s | 5.4 s |
| stdout | one JSON object on one line (`type: result`, ~1.9 KB) | 4 JSONL events: `thread.started`, `turn.started`, `item.completed` (agent message), `turn.completed` |
| stderr | empty | 453 bytes: a human-approval warning about `codex exec` (informational; not an error) |
| Reply | `PONG` | `PONG` |
| Session id | `session_id` present (UUID) | `thread_id` in `thread.started` (UUID) |
| Model identification | present: `modelUsage` key `claude-sonnet-5-5` (no model was requested; the account default) | **absent** from every event: UNKNOWN |
| Terminal event | `type: result`, `subtype: success`, `is_error: false`, `terminal_reason: completed` | `turn.completed` |
| Files changed in the working directory | none | none |

Token usage (as reported by each host; the sanitized copies are under `examples/ah03/real/`):

| Field | Claude Code | Codex CLI |
| --- | --- | --- |
| Input (uncached) | 2 (`input_tokens`, documented as excluding cache) | 6,986 **derived** = 16,586 - 9,600 |
| Cache read | 649 | 9,600 (`cached_input_tokens`) |
| Cache write | 2,356 (`cache_creation_input_tokens`) | 0 (`cache_write_input_tokens`; field not in the documented example) |
| Output | 5 | 6 |
| Reasoning / thinking | 0 (`thinkingTokens`; relation to output tokens not documented) | 0 (`reasoning_output_tokens`) |
| Total input (no cache re-added) | 3,007 derived | 16,586 (the host's `input_tokens`) |
| Host duration | `duration_ms` 1,046 | not reported |
| Host cost estimate | `total_cost_usd` 0.0095429 (client-side estimate) | not reported |
| Billed cost | UNKNOWN (not observable) | UNKNOWN |
| Subscription usage | UNKNOWN (not observable from CLI output) | UNKNOWN |

For a one-word reply the hosts still consumed thousands of input tokens (Claude: 3,007 including cache classes; Codex: 16,586), which is the hosts' own context, not the task. Plan-limit consumption of these two runs is **UNKNOWN**; this document makes no cost or saving claim.

## Synthetic fixtures versus real output

| Aspect | Synthetic (AH-02, from documentation) | Real | Handling |
| --- | --- | --- | --- |
| Claude result core fields (`type`, `subtype`, `is_error`, `duration_ms`, `num_turns`, `session_id`, `total_cost_usd`, `usage.*`, `modelUsage.<model>.*`) | as documented | all present with the documented names and types | compatible; no change |
| Claude extra fields (`stop_reason`, `terminal_reason`, `ttft_ms`, `subagent_stats`, `permission_denials`, `uuid`, `credential_expires_at`, `fast_mode_*`, nested `usage` objects, `modelUsage.*.{contextWindow, maxOutputTokens, canonicalModel, provider, costBasis, ...}`) | absent | present | ignored by the normalizer (no failure); `costBasis` could later qualify the estimate |
| Claude thinking tokens | `UNKNOWN` (not reported separately) | `modelUsage.<model>.thinkingTokens` and `usage.output_tokens_details.thinking_tokens` present (0) | **changed**: `reasoningTokens` is now read from `thinkingTokens` when every model reports it; whether thinking tokens are already inside `output_tokens` is still undocumented and no total adds them |
| Codex usage fields | `input_tokens`, `cached_input_tokens`, `output_tokens`, `reasoning_output_tokens` | all four present, **plus** `cache_write_input_tokens` | **changed**: read as `cacheWriteTokens` when present; a value above 0 raises a warning because its relation to `input_tokens` is unknown |
| Codex `input_tokens` includes cached | inferred from the documented example | `cached_input_tokens` (9,600) <= `input_tokens` (16,586) again | still **inferred**; one consistent observation is not documentation; warning kept |
| Codex model / duration / cost | absent | absent | stay UNKNOWN |
| Codex agent message item | `item.completed` with `item.text` | also carries `phase: final_answer` | compatible |
| Codex stderr | none assumed | approval warning text | the classifier must not treat arbitrary stderr text as failure; its auth/limit hints did not fire |

## What this does and does not verify

Verified by these two runs: the adapters' argv was accepted by both hosts (including `--tools ""`, `--setting-sources user`, `--strict-mcp-config`, `--disable-slash-commands`, `--permission-prompts none`, `--no-session-persistence` and, for Codex, `--ephemeral --ignore-user-config --ignore-rules --skip-git-repo-check --sandbox read-only -C <dir> -` with the prompt on stdin); the preflight status commands work; the sanitized outputs parse and normalize; success classification matches the real terminal events; no file was changed.

**Not** verified: that `--tools ""` or the Codex read-only sandbox actually stop a tool call (the model made none); that hooks, skills, or MCP servers were really not loaded (no evidence either way); exit codes and output for failures, rate limits, or auth errors; timeout and cancellation against a real host; the Windows `.cmd` shim with hostile arguments; behaviour with a longer or tool-using prompt; the effect on plan limits.

## Fixtures kept

`examples/ah03/real/`: `claude-result.sanitized.json`, `codex-events.sanitized.jsonl`, `codex-stderr.sanitized.txt`. Replaced: session/thread ids, the result uuid, `credential_expires_at`. Kept: every field name, type, and number. Hygiene is checked by `tests/python/test_real_fixtures.py` (no user paths, account markers, UUIDs, or token shapes). The adapter result files, which contain local paths, were not kept. `.gitattributes` marks the directory `-text` so line endings are never rewritten.
