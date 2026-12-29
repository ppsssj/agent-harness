# AH-08 Token Analysis of the AH-07C Runs (raw data only)

No AI call was made for this analysis. Sources: the raw stream logs of the real calls that used `--output-format stream-json` (AH-07C group A, group C's three calls, and the two P3A-1a pilot calls), the controller ledgers, and the host-reported cost estimates of 12 real calls. Group B and the first P3A-1 run used the single-result JSON output and have no per-request data. The script is `examples/ah08/analyze_calls.py`; the per-request output is `examples/ah08/results/per-request-analysis.json`. Facts, observations, hypotheses and UNKNOWN are marked.

Earlier analyses ([AH_07A](AH_07A_TOKEN_INVESTIGATION.md), [AH_07B](AH_07B_CONTEXT_ENGINEERING.md), [AH_07C](AH_07C_EVALUATION.md)) are not repeated; this document adds what the stream data newly shows and corrects two statements.

## 1. Per call, per request

| Call | CLI runs | Model requests (distinct responses in the stream) | Tool calls | `num_turns` (host) | First context = shared prefix read + new write | Last context |
| --- | --- | --- | --- | --- | --- | --- |
| A implement | 1 | 5 | 11 | 12 | 7,762 = 3,807 + 3,953 | 32,540 |
| C implement | 1 | 3 | 9 | 10 | 20,350 = 3,807 + 16,541 | 31,479 |
| C retry | 1 | 2 | 2 | 3 | 21,364 = 5,596 + 15,766 | 22,268 |
| C review | 1 | 1 | 0 | 1 | 10,501 = 3,223 + 7,276 | 10,501 |
| P1a implement | 1 | 2 | 2 | 3 | 10,034 = 3,807 + 6,225 | 14,622 |
| P1a review | 1 | 1 | 0 | 1 | 12,117 = 3,223 + 8,892 | 12,117 |

| Call | Fresh input | Cache read | Cache write | Output (reasoning reported separately) | Known total | Host cost estimate | Prompt bytes | Duration |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A implement | 10 | 83,181 | 28,731 | 10,927 (2,197) | 122,849 | 0.2325 | 3,671 | 129.3 s |
| C implement | 6 | 47,174 | 27,670 | 10,759 (2,530) | 85,609 | 0.2230 | 33,442 | 124.7 s |
| C retry | 4 | 26,958 | 16,670 | 957 (199) | 44,589 | 0.0790 | 35,825 | 11.8 s |
| C review | 2 | 3,223 | 7,276 | 1,584 (913) | 12,085 | 0.0453 | 11,309 | 16.3 s |
| B implement (no stream) | 14 | 127,919 | 31,442 | 12,398 (n/a) | 171,773 | 0.2626 | 3,671 | 130.1 s |
| P3A-1 implement (no stream) | 18 | 209,499 | 37,611 | 19,186 (4,563) | 266,314 | 0.3633 | 3,889 | 185.1 s |

## 2. Established facts

1. **The stream reconciles with the host exactly.** For all six streamed calls, the sum over distinct responses of fresh input + cache read + cache write equals the host's final total input. No token is counted twice, and the stream's repeated events (one per content block) are one response each (the retry sample has four events and two responses).
2. **`num_turns` is not the number of model requests.** It equals tool calls + 1 in every streamed call (11+1, 9+1, 2+1, 2+1, 0+1). The model requests are the distinct responses (5, 3, 2, 2, 1). **Correction:** AH-07A said the P3A-1 call had 21 requests that each re-read a growing context, and AH-07C labelled `num_turns` "model requests". Both are wrong. P3A-1's 21 means 20 tool calls; how many requests it made is UNKNOWN (no stream), but the stream calls suggest far fewer than 21.
3. **The host's cost estimate is exactly linear in the four token classes.** A least-squares fit over 12 real calls reproduces every estimate with a residual of 0.0000 USD at **fresh input 2.00, cache read 0.10, cache write 4.00, output 10.00 USD per million tokens**. This is the price the host's own estimate implies for this model and CLI version (`claude-sonnet-5-5`, Claude Code 2.1.330). It is not an official price list and may change. Stored with its basis in `examples/ah08/implied-price-weights.json`.
4. **Token totals are a poor proxy for cost.** Cache reads are 27 to 79 percent of the known tokens but 1 to 6 percent of the estimated cost; cache writes and output are 94 to 99 percent of it:

| Call | Cache read share of tokens | Cache read share of cost | Cache write share of cost | Output share of cost |
| --- | --- | --- | --- | --- |
| A implement | 68% | 4% | 49% | 47% |
| C implement | 55% | 2% | 50% | 48% |
| C retry | 60% | 3% | **84%** | 12% |
| C review | 27% | 1% | 64% | 35% |
| C whole run (0.3472 USD) | 54% | 2% | 59% | 38% |
| P3A-1 implement | 79% | 6% | 41% | 53% |

5. **A fresh session starts from a shared cached prefix.** The first request of every implementer session read 3,807 tokens from the cache (the host's system prompt and tool set), every reviewer session 3,223. This is the measured size of that fixed part; everything else in the first context was newly written. The retry session read 5,596, i.e. 1,789 tokens more than the shared prefix: the task text (identical to the first call's) was a cache hit, the rest was not.
6. **The retry call re-sent the whole first pack.** Its first request wrote 15,766 new tokens, 84 percent of the call's cost, for a fix whose output was 957 tokens. The retry prompt was 35,825 bytes: task 3,671 + pack 31,432 + 722 bytes of harness text and feedback.
7. **The harness's own text is negligible.** The first prompt of C is 33,442 bytes: task 3,671 + pack 29,621 + 150 bytes of separators (0.4 percent). Role and policy descriptions are not sent to the model; the only fixed harness text is the reviewer instruction (about 1 KB) and the retry feedback (about 0.6 KB).
8. **The context pack did not reduce the volume of context; it reduced the number of requests.** A explored with 3 reads of 29,214 characters and one search; C's pack was 29,621 bytes. A needed 5 requests and 83,181 cache-read tokens against C's 3 and 47,174, which is a difference of only 0.0036 USD in the cache-read class (whole call: 0.2325 against 0.2230 USD). Cache writes (28,731 against 27,670) and output (10,927 against 10,759) were nearly equal.
9. **Output is 9 to 13 percent of the tokens of an implementation call and 38 to 48 percent of its cost.** The generation time follows it: 100 to 125 s for about 10.8k output tokens.
10. **Input-side usage is available mid-stream; output usage is not.** Per-response input figures are complete when the response ends; the per-response output figure in the stream is a snapshot (16 and 154 against a final 4,563 in the pilot) and is unusable.

## 3. Observations

- A's three reads match in size three of C's four pack files (worker.ts, workerLog.ts and the example test, with line numbers added); it did not read the fourth (`fakeAdapters.ts`, 3.2 KB) and made one search. So that file was probably not needed, but the data cannot say which parts of the other three were used.
- C's retry used 2 requests and 2 edit calls; the whole fix was two small edits.
- Reviewer sessions cost 0.045 to 0.049 USD each (1.2k to 1.6k output tokens, 7.3k to 8.9k cache write). The review in C saw only the diff of `worker.ts` (the AH-07C defect), so its small context reflects missing input, not efficiency.
- The tool results returned to the model were small in C (1,167 characters in the first attempt, 214 in the retry) and large in A (31,877 characters): the pack replaced the reads.

## 4. Hypotheses checked against the data

| Hypothesis | Verdict | Evidence |
| --- | --- | --- |
| New sessions pay a large fixed system prompt and cache creation cost | **Partly confirmed, and small** | the shared prefix is 3.2k to 3.8k tokens and is a cache read (about 0.0004 USD); the session overhead that costs money is the task text and pack written fresh |
| The context pack contains information the task does not need | **Plausible, not proven** | one pack file was not read by the exploring group; per-part use is UNKNOWN |
| A retry re-sends context it does not need | **Confirmed** | fact 6; the lint error was at one location of one file |
| The reviewer got too much or too little | **Too little in C** (test file missing); the size of what it got was small | AH-07C finding, fixed |
| Tool calls and turns inflate cost through accumulated context | **Real but cheap** | context grew 7.8k to 32.5k over 5 requests in A, but cache reads are 4 percent of its cost |
| Harness policy and role text take a large share of the prompt | **Rejected** | fact 7 |
| Cache hits decide latency and cost | **Cost: yes (cache write is 20 times a read); latency: UNKNOWN** | fact 3; no timing per request exists in the logs |
| Thinking tokens are a separate large item | **Not established** | 199 to 2,530 per call; whether they are a subset of the reported output is not verified |

## 5. What the data cannot show

Per-request figures for group B and the first P3A-1 run (single JSON result only); the host's tokenizer and therefore token counts of the prompt parts (the byte-to-token ratio used elsewhere is an estimate); how much of each pack file the model used; request-level latency; whether `--effort` or a smaller tool set changes the shared prefix or the thinking tokens; billed cost and subscription usage (UNKNOWN).

## 6. What follows for optimization

By cost, the levers in order are: cache writes (newly written context: the pack, the retry context, the review input, a fresh session's task text) and output (the volume of code written). Cache reads, which dominate the token total, hardly matter for cost, so a token budget that counts them equally to writes is a weak cost control (it stays as the safety limit, unchanged). Reducing a retry's context is the largest single item the data supports; reducing the pack is the next; the output volume is mostly set by the task and is the part the harness can least change except by splitting work. See [AH_08_OPTIMIZATION_DESIGN.md](AH_08_OPTIMIZATION_DESIGN.md).
