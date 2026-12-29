# AH-08 Optimization Design: Deterministic First, Adaptive Context, Adaptive Routing, Budget Control

Goal: cut AI execution cost without lowering the safety or the verifiability of a completed task. The harness stays project-independent: nothing below depends on Peephole or on a language; project-specific parts live in the profile layer. Evidence for each choice is in [AH_08_TOKEN_ANALYSIS.md](AH_08_TOKEN_ANALYSIS.md). Expected effects are **estimates from that data, not measurements**; none is reported as a saving until the evaluation in [AH_08_EVALUATION_PLAN.md](AH_08_EVALUATION_PLAN.md) has been run.

## 1. Where the cost is (from the data)

Estimated cost of a C-like run (0.347 USD): cache write 59 percent, output 38 percent, cache read 2 percent. The retry call alone spent 84 percent of its cost on writing a context that repeated the first call's pack. The optimization therefore aims at newly written context and avoidable calls, not at the token total.

## 2. Decisions

| Area | Decision | Status | Expected effect (estimate) | Risk and guard |
| --- | --- | --- | --- | --- |
| Retry context | A retry gets the error locations that the failed checks printed, with 20 lines of context, plus the structured failure and the list of changed files, instead of the whole first pack again. If any failed check printed no location, a location points outside the changed files, or the excerpts do not fit, the whole pack is used and the reason is recorded (`context_pack.fallback`) | **implemented** (`context.retry`, default `excerpts`; `full` keeps the old behaviour) | the retry's first request would write about 3k to 5k tokens instead of 15.8k: roughly 0.04 to 0.05 USD of 0.079 USD for that call, about 12 to 15 percent of a C-like run | a model that needs wider context asks for it with its read tool (kept); incomplete excerpts never count as complete |
| Cache-aware order | Files the step may write go last in the pack, so that the unchanged prefix is byte-identical between attempts and can be a cache read | **implemented** (`context.stableFirst`, default true) | only matters when a later session shares the prefix, i.e. the whole-pack fallback; small | none known; order is recorded |
| Context selection | An entry may be `path#L10-L80`, so a project can supply only the part of a file the step needs. Function- or type-level selection needs a language parser | **range syntax implemented**; parsers **not built** | a pack of whole files is as large as what an exploring agent reads (analysis fact 8), so selection is the next lever; its size is unknown until a task is tried | core stays language-neutral; an optional provider (a profile-layer program that prints ranges for a task) is the intended seam, documented, not built |
| Review input | The reviewer must see the whole change. The review pack reports what it could not include (truncated diff, files left out, unsafe or sensitive paths); if anything is missing the run stops with `REVIEW_CONTEXT_INCOMPLETE` and no reviewer call is spent | **implemented** | prevents a repeat of the AH-07C defect (a review that never saw the test file); costs nothing | a large change blocks instead of being reviewed partially; the limit is set by `context.maxBytes` |
| Failure class | Every failed check is labelled by its own output: STYLE, LINT, TYPE, TEST or UNKNOWN, and its locations are extracted. Used for routing the retry context and for the report; it never decides pass or fail | **implemented** (generic patterns: ESLint stylish, tsc, `path:line:col`, Prettier warnings) | enables the retry excerpts | a format the patterns do not know gives UNKNOWN and the whole-pack fallback |
| Fast failure | `commands.failFast` in the profile: after the first failed check the remaining ones are recorded as `NOT_RUN` (`SKIPPED_AFTER_EARLIER_FAILURE`). A run can complete only when every required check ran and passed | **implemented, off by default** | saves the time of the skipped checks on a failing attempt (about 25 s of unit tests in the Peephole runs); no token effect | none for safety: a skipped check is `NOT_RUN`, and the verifier does not accept it |
| Formatter and autofix | The existing controller-run fixers (`commands.fix`) stay. They changed nothing in AH-07C, so no value is claimed. A lint autofix (for example ESLint `--fix`) can be added in a profile when a project has fixable rules | **reused, nothing new in core** | unknown | a fixer writing outside the scope still stops the run |
| Deterministic only | `ah workflow checks` runs an approved profile's checks on a tree with no model call, and the verifier decides | **implemented** | removes the whole AI cost for work that needs no AI | profile must be APPROVED and match the owner's digest; evidence outside the project; the tree is hashed before and after |
| Modes | `routing.mode` in a spec: `lightweight`, `standard`, `high_assurance` are floors, checked when the spec is loaded (`high_assurance` needs review `always`, independent checks, unknown usage blocking). `deterministic_only` is the checks command. `suggest_mode` advises from facts (sensitive path gives `high_assurance`; unknown size is never small) and never lowers a chosen mode | **implemented** | prevents under-reviewing; savings only from not over-assigning | cost is not an input that can lower a floor |
| Budget control | See section 3 | **implemented, with limits** | stops an overrun one response earlier than waiting for the call to end, for the input side only | see section 3 |
| Cost view | `workflow usage --price-weights` adds an estimated cost per token class from stated weights, labelled with their basis | **implemented** | makes the real cost drivers visible | weights are implied by the host's estimate, not a price list |

## 3. Budget control: what can and cannot be enforced

| Limit | When it acts | Notes |
| --- | --- | --- |
| Agent calls, retries | before each call, exact | unchanged |
| Wall time | during a call (timeout and process-tree kill) | unchanged |
| Prompt size (bytes) | before the call, exact | unchanged (`maxPromptBytes`) |
| Total tokens, output, uncached input, per step | after a call, before the next | unchanged; cache reads stay in the total |
| **Input-side tokens of one call** | **during** the call, when the host's stream shows the completed responses reaching the remaining total budget (`budget.enforceStreamInput`, needs `claudeStream`) | new, off by default. It stops the child process after the response that crosses the cap; that response is already paid for. Output tokens cannot be limited this way (not reliable mid-stream). A stopped call has no final usage, so its usage stays UNKNOWN and the next call is blocked by the normal rule. A call stopped this way is never retried |
| Retry before it starts | reported, never enforced | the retry event records known tokens, remaining budget and the last same-step call as an upper-bound guess (`enforceable: false`, `mayExceedRemainingIfSameSize`). It must not refuse a retry: in AH-07C the guess said the retry would not fit, and the retry used about two thirds of the remaining budget and fitted |
| Dollars per call (`--max-budget-usd` of the CLI) | not used | exists in the local CLI help; its stop behaviour and output are unverified without a real call |
| Turns per call | not available | no such option in the installed CLI |

Offline verification covers the parser against a real stream sample, a synthetic child process that is killed early, and the policy and budget logic. **Not verified: that the real CLI delivers each response's usage promptly while it works** (the logs carry no timestamps). Until a real run shows it, the stream cap is an opt-in mechanism, not a guaranteed limit.

## 4. Session reuse: studied, not adopted

Local help: `--resume <id>`, `--continue`, `--fork-session`, `--session-id`, `--no-session-persistence`; the harness uses the last one on purpose and blocks the others. Public documentation (Claude Code headless and prompt-caching pages): `-p` works with `--resume`; the cache stays warm for one cache lifetime after the last request, and after that a resumed conversation writes its cache again. Our logs show a 1-hour cache write for the implementer sessions.

| Option | Cost effect (reasoning) | Other effects |
| --- | --- | --- |
| New session (current) | pays the task and context as a cache write each time (retry: 15.8k tokens) | clean, reproducible, no stale claims |
| Resume the implementer session for the retry | the earlier conversation is a cache read if within the cache lifetime (about a tenth of a write) but is carried whole, so the prompt grows by the whole history; after the lifetime it is a write again | keeps the model's own earlier claims and permissions; harder to reproduce; the session file becomes part of the evidence; policy changes between attempts would not apply |
| New session with compact retry context (adopted) | writes a few thousand tokens | clean and auditable |

Rule fixed: an implementer session is never reused for the independent reviewer. A resume experiment (same task, compact context against resume, measured cache read and write) is listed in the evaluation plan and needs approval; no saving from resume is assumed.

## 5. Not adopted, and why

- **Skipping or weakening a review to save cost.** Cost is never an input to lower a floor; a `risk` review is mandatory on sensitive paths, test changes, large or unmeasurable diffs, retries and fixer edits.
- **Dropping the check outputs from the retry.** The failed check and its error lines stay; only repeated whole files go.
- **A language-specific parser in core.** It would tie the harness to one language; the range syntax and a provider seam keep it general.
- **Lowering the thinking effort (`--effort`).** Thinking tokens were 199 to 2,530 per call (up to about 11 percent of a call's estimated cost if they are priced as output, which is not verified); the quality effect is unknown, and changing it would confuse any comparison. Candidate for a later controlled test only.
- **Choosing a cheaper model per step.** The local CLI accepts `--model`, but no quality or cost evidence for other models exists here; the model stays the default and is recorded per call.
- **A hard dollar cap per call.** Unverified behaviour; see section 3.
- **Counting cache reads out of the token budget.** The total stays as it is; the cost view is separate.

## 6. Expected size of the effect, honestly

On a C-like run the retry compaction is worth about 12 to 15 percent of the estimated cost; selecting parts of the pack could add some, unknown until tried; both leave the output (38 percent of the cost, set by the volume of code) untouched. A 30 percent reduction is therefore **not expected from these changes alone**; reaching it would also need less output (smaller tasks, fewer wrong first attempts). The 30 percent is an exploratory target in the evaluation plan, not a promise.
