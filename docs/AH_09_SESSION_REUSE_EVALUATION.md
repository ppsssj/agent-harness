# AH-09 Session Reuse Evaluation

Sections 1 to 5 are the investigation and the design, **committed before any real call of this experiment**. The result is appended as section 6 and nothing above it is edited afterwards.

## 1. What the local CLI and the public documentation say

Local `claude --help` (version 2.1.330): `-r/--resume [value]`, `-c/--continue`, `--fork-session`, `--session-id <uuid>`, `--no-session-persistence` (print mode only: "they can't be resumed"). Public pages read for this evaluation (Claude Code headless, sessions, CLI reference and prompt caching):

| Question | Answer | Status |
| --- | --- | --- |
| Resume with `-p` | `--resume <id>` and `--continue` work in print mode | documented |
| Tool permissions on resume | pass `--tools`, `--allowedTools`, `--disallowedTools` again; under `claude -p --resume` the permission mode is the one a new `claude -p` run starts in unless given | documented; whether `--setting-sources` persists: NOT STATED |
| Project path | sessions are stored per project directory (`~/.claude/projects/<project>/<id>.jsonl`); `--resume <id>` searches the current project, then all projects | documented |
| Usage on resume | the run "reports the conversation's whole total, earlier runs' spend included" | documented for cost; **how the token fields behave is measured here** |
| Stream with resume | NOT STATED | measured here |
| Cache lifetime | one hour for the main conversation within plan usage, five minutes past plan limits or for helper requests; `promptCacheTtl` / `CLAUDE_CODE_PROMPT_CACHE_TTL` change it | documented |
| Resume and cache | within the lifetime the unchanged prefix is read from the cache; after it the input is recomputed and written again | documented |
| New session and another session's cache | sequential sessions share a prefix "only when the git status snapshot taken at startup matches"; the prefix match is exact, in the order system prompt, project context, conversation | documented (explains the 3.8k-token shared prefix seen in all our calls) |
| Stale context | a resumed conversation keeps its original system prompt; whether project rules (CLAUDE.md) are re-read on resume: NOT STATED; two runs on one session can lose messages in its transcript | documented / UNKNOWN |
| Interrupted run | resume "leaves the interrupted turn as it is" unless `CLAUDE_CODE_RESUME_INTERRUPTED_TURN=1` | documented |
| Pricing multipliers | not on these pages | measured indirectly: the host's own estimate implies cache write 4, cache read 0.10, fresh input 2, output 10 USD per million tokens ([AH_08_TOKEN_ANALYSIS.md](AH_08_TOKEN_ANALYSIS.md)) |

Risks that follow for a product use: the session transcript is written under the user's profile directory (not under the project or the evidence directory), so a resume adds an artifact the harness does not control; a resumed session carries the model's earlier statements and the earlier permission context; policy changes between attempts would not reach it; two resumes of one session are not reproducible. Evidence binding for an interrupted or resumed run would need the session id, the transcript hash and the result events to be recorded together; none of that exists yet.

## 2. Question and scope

Does resuming the implementer's own session for a retry cost less, and fix at least as well, as a fresh session that is given a compact description of the failure? One run per arm, a synthetic project, no product code. **Nothing is adopted into the harness from this experiment**; the global refusal of `--resume` stays, and the experiment uses its own runner (`examples/ah09/session/session_experiment.py`).

## 3. Design (frozen)

**Project (identical for both arms, created by the same function):** a Git repository with a stub `src/dur.py` (`parse_duration` raises `NotImplementedError`), visible tests `tests/test_dur.py` (three examples), nothing else. Write scope: `src/dur.py` only.

**Preparation (identical procedure, one real call per arm):** the prompt in `fixture.PREP_PROMPT` asks for `parse_duration` for strings such as `1h30m`, `45s`, `2m`. The session is kept on disk in both arms.

**Intended failure:** a hidden requirements check outside the project (`examples/ah09/session/requirements_check.py`) requires days (`d`), upper-case units, ignored surrounding whitespace and the exact message `invalid duration: <text>` for invalid input. None of these is in the first prompt, so a first attempt is expected to fail it. If an arm's first attempt already passes, that arm is **INCONCLUSIVE** and its retry call is not made.

**Retry (one real call per arm), identical new facts:**
- S1: a **new** session (not kept) receives the short task, the current content of `src/dur.py`, the stated requirements and the structured failure output of its own check.
- S2: the **prep session is resumed** (`--resume <id>`, tools and flags passed again, session kept) and receives only the stated requirements and the same structured failure output.

**Limits:** at most four real Claude Code calls in total; 120 seconds per call; 100,000 known tokens for the experiment (and the shared AH-09 budget of 11 calls and 450,000 tokens); subscription login only; no Codex; no paid API; no repeat of a failed call. Each call is monitored by the stream input cap (remaining experiment budget); output tokens cannot be capped during a call, so a call can still end above its share. An UNKNOWN usage stops the experiment.

**Measured per call:** fresh input, cache read, cache write and output tokens as the result event reports them; the stream's own responses (count, context at the first and last request, and their sum); CLI executions; duration; the host's cost estimate (and the estimate by token class with the implied weights); the arrival time of each response's usage; tool calls. **Preparation and retry are reported separately**, and for the resumed call the figure of the result event is compared with the sum of the responses in its own stream, because the documentation says the result covers the whole conversation; the retry's own cost is the stream-derived one when they differ.

**Success of an arm:** after the retry, the visible tests and the requirements check both pass and only `src/dur.py` changed. **Decision rules:** one run per arm shows what happened, not how often; no saving or ranking is claimed; differences in prep outcomes between arms are reported; the experiment cannot make session reuse a product feature by itself.

## 4. Frozen artefacts (SHA-256 of the files at the commit that contains this section)

| File | SHA-256 |
| --- | --- |
| `examples/ah09/session/requirements_check.py` | `5e5cd6979422dfadae350dbb797d918aa7852bcb8479452d7af9af8373550b07` |
| `examples/ah09/session/fixture.py` (project, prompts, retry templates) | `40a6f03bfb22262c3c0b2556ffae97ed68eeb0040e384c62b60fbcc378a48949` |
| `examples/ah09/session/session_experiment.py` (runner) | `184d862cb6dec6de5a63c71b0b4620d2ada3b7d08ce12849abda4c61decb4ce0` |
| `examples/ah09/sampling.py` | `291da1c4cafb4e2714e55052930da6043b97347a3578e8c8a490ed07ef30e0b1` |
| `examples/ah09/budget_ledger.py` | `7038720e6965a4357a0419d5cb1eb49d9fe13639b85509f24f7a175eb8fe997e` |

Offline verification of the runner (`tests/python/test_session_experiment.py`, mock host executable, no AI): the resume flag appears only on the S2 retry and with the id the prep reported; both preps keep the session, the S1 retry does not; the harness adapter's tool, permission and sandbox flags are present in every call; a retry that edits outside its scope is not a fix; an arm whose first attempt passes is inconclusive; the shared budget stops a call before it starts and an UNKNOWN usage blocks.

## 5. Not covered

The interaction with the real CLI's session storage beyond these two sessions, behaviour after the cache lifetime, repeated resumes, a resumed session for a real project with Git status changes, quality over many tasks, and anything about the independent reviewer (an implementer's session is never reused for a reviewer; that rule is not under test).

## 6. Result (appended after the run; sections 1 to 5 were committed first, in `0e58e2f`)

Four real calls, 8 to 9 seconds each, one per step and arm, all inside the limits (120 s per call, four calls). Raw data: `examples/ah09/results/session/session-experiment-result.json`. Both arms ended **`FIXED`**: after the retry the visible tests and the hidden requirements check passed and only `src/dur.py` changed (scope respected in both).

### 6.1 What each call used (per-run `usage` of the result event; one run per arm)

| Call | Requests | Tool calls | Fresh | Cache read | Cache write | Output | Known tokens | Cost estimate | Time |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S1 prep (new session, kept) | 3 | Read 2, Write 1 | 6 | 17,092 | 3,424 | 525 | 21,047 | 0.0207 | 8.4 s |
| **S1 retry (fresh session, compact context)** | 3 | Read 1, Write 1 | 6 | 19,867 | 2,220 | 729 | **22,822** | **0.0182** | 8.6 s |
| S2 prep (new session, kept) | 3 | Read 2, Write 1 | 6 | 17,096 | 3,435 | 541 | 21,078 | 0.0209 | 6.4 s |
| **S2 retry (resumed session)** | 2 | Write 1 | 6 | 14,846 | 1,032 | 705 | **16,589** | **0.0127** | 8.8 s |

Totals per arm (prep plus retry): S1 43,869 tokens, 0.0389 USD; S2 37,667 tokens, 0.0336 USD. The cost estimates are the host's (and equal the implied per-class weights to four decimals); billed cost and subscription usage are UNKNOWN. The four preparation calls of the two arms are within 0.2 percent of each other, as the identical procedure should give.

First request of the retry: S1 read 5,598 and wrote 1,329 tokens (the task, the file and the facts as a new prompt, plus a shared prefix); S2 read 7,242 and wrote 362 (the whole earlier conversation was a cache read). Context at the first request: 6,929 against 7,608.

### 6.2 Findings

1. **The result of a resumed call reports the whole conversation, not the call.** For S2 the result's `modelUsage` was 37,667 tokens and its `total_cost_usd` 0.0335: exactly the preparation (21,078 tokens, 0.0209) plus the retry's own per-run `usage` (16,589 tokens, 0.0127). The result's per-run `usage` field and the sum of the responses in the call's own stream both give the call's own figure. The harness normalizer reads `modelUsage`, so for a resumed call it would count the earlier turns again. The experiment ledger did exactly that (it counted 102,614 tokens against the experiment limit of 100,000); the per-run total of the four calls is **81,536**, inside the limit. The normalizer now flags the situation (`MODEL_USAGE_EXCEEDS_RUN_USAGE`, values unchanged), and any future use of resume must account with the per-run figures.
2. **The retry with the resumed session was cheaper in this pair:** 16,589 against 22,822 known tokens (27 percent fewer), 0.0127 against 0.0182 USD (30 percent less), 2 against 3 requests, the same time. The resumed call needed no file read, because the earlier turns already held the file. **This is one pair and is not distinguishable from noise:** two equal configurations differed by about 40 percent in AH-07C, and the two arms did not start from the same failure (see 3).
3. **The intended failure was not the same in both arms.** The same check failed, but S1's first attempt failed 3 of its 5 requirement tests and S2's failed 1 of 5, so the retries were not equally hard. The hidden-check design guarantees a failure, not the same failure.
4. **Usage reaches the stream while the call is working.** In all four calls (and the PR #82 review) the first response's usage appeared 2 to 5 seconds into calls of 6 to 9 seconds (the review: 11 s of 30 s), so the stream cap can act before a call ends. Observed with 0.5 second polling on five calls; the cap never fired because no call came near its limit.
5. **Resume worked in print mode with the stream output** when the tool and permission flags were given again and the session had been kept; the earlier session id from the result event was enough. A resumed session carries the earlier model turn and its earlier permission context; both calls stayed inside the write scope, so nothing was lost or widened here, which says nothing about longer sessions.
6. **Side effect:** keeping a session writes its transcript under the user's profile directory, outside the project and outside any evidence directory. Two such transcripts (S1 and S2 prep) now exist there; they were left in place and are not part of the evidence.

### 6.3 Decision

Not adopted. The harness keeps refusing `--resume` and keeps `--no-session-persistence`. A single pair showing a lower cost for the resumed retry is a reason to test it again under the evaluation plan (same failure in both arms, several runs, a realistic project), not a reason to change the product. The conditions that would have to hold first: accounting from the per-run figures, a recorded session id and transcript hash in the evidence, a rule that a resumed session is never given to a reviewer (unchanged), and a decision about where transcripts may live.
