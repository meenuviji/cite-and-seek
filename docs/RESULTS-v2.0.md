# Cite & Seek: v2.0 Results

An agentic loop (semantic search, grep and file reading) answered 8 of 9 held-out questions correctly, against 5 of 9 for the frozen one-shot RAG baseline, with no new wrong answers and at about 2.2 times the cost per correct answer [2]; by the rule preregistered in decision 26, the verdict is supported. The sample is small: the paired interval [−0.07, 0.63] includes zero [2], and on the tuning split the agent correctly refused fewer unanswerable questions (4/6) than RAG (6/6) [5]. On held-out, the gain came mostly from searching again after a retrieval miss, not from the file-reading mechanism the experiment was designed to test.

Every number cites a file in `results/` or `docs/`; see Sources. Proportions are count/n = rate [95% Wilson]. One question is 11 points on 9 held-out answerable questions and 50 points on 2 unanswerable.

## 1. Question and design
Does an agentic loop with tool choice (`semantic_search`, `grep`, `read_file`, then `propose_answer` or `abstain`) answer more held-out questions correctly than frozen one-shot RAG v1.0 (decision 25), without adding wrong answers? Both arms use `gpt-5.4-mini-2026-03-17` at temperature 0, the v02 citation and abstention rules, and the same judge (`gemini-3.6-flash`, prompt sha256 `d58bd678…`) [1]. The arms differ in more than retrieval: the agent also had two tuned instruction revisions, one validator retry with feedback, and multiple model turns. No multi-query RAG baseline was run, so the gain cannot be attributed to agentic tool choice rather than to issuing more queries. The hypothesis, guards, and verdict tiers were preregistered in decision 26 before any tuning-split or held-out output was seen; the verdict tiers were amended in `c50ddd1` after dev-set smoke-test outputs. The agent was frozen in decision 27 (instructions revision 2, sha256 `d774d48f…`) before any agent run was judged and before the held-out run [1].

## 2. Headline: verdict supported
| Held-out (9 answerable, 2 unanswerable) | RAG v1.0 | Agent |
|---|---|---|
| Judged correct | 5/9 = 0.556 [0.27, 0.81] | **8/9 = 0.889 [0.57, 0.98]** |
| Judged incorrect (guard: at most 3/9) | 2/9 (Q005, Q006) | 0/9 |
| Correct abstentions (guard: at least 1/2) | 2/2 | 2/2 |
| Ledger-verified citation validity (cited lines were read; not that they support the claim) | n/a | 18/18 |
| Halted | n/a | 0 |

Under the preregistered counting rule the verdict is **supported**: the gain is +3 (the threshold is 3), both guards pass, and the agent lost no question RAG got right (paired counts: 5 both correct, 3 agent only, 0 RAG only, 1 neither) [2]. The paired difference is +0.33, and its Newcombe interval of [−0.07, 0.63] includes zero [2]. Nine questions cannot confirm the gain statistically. The verdict is the outcome of a rule fixed in advance, not a significance claim. The one remaining failure, Q024, was abstained on by both arms [2]. Under owner labels for the three recoveries, the gain is also +3 (decision 28). The abstention guard (at least 1 of 2) fails only if both unanswerable questions are answered, so passing it is weak evidence. The agent's tuning abstentions (4/6) would have failed the decision 24 keep rule (5/6).

## 3. Mechanism (observation, not a preregistered sub-claim)
The three held-out recoveries were Q005, Q006, and Q028 [2]. Q005 and Q006 were retrieval misses in v1.0, with no golden file in the top 10 [4]. The agent answered both after a second `semantic_search` and called neither `grep` nor `read_file` [3]. Of the three recoveries, only Q028 used `read_file` [3]. On held-out the agent gained mostly by searching again, not by reading files. The preregistered sub-claims were about `read_file` and `grep`, so this re-searching is reported as an observation. It was not predicted or tested as a hypothesis.

## 4. Sub-claims on the final tuning run (optimistic)
These IDs come from tuning failures, so the results are optimistic (decision 26) [5].
- **(a) `read_file` recovers chunk-boundary failures: supported for Q009, Q033, and Q034.** Each called `read_file` on the deciding file, `app/services/order_service.py`, and was owner-labelled `correct`. Q021 was also owner-labelled `correct`, but without `read_file`: the deciding file `app/auth_utils.py` reached it through a search chunk [5]. This tuning support is not independent evidence: the revision-1 instructions were written in response to these questions' behaviour (decision 26 revision log). The only independent instance of `read_file` recovering an answer is held-out Q028 (section 3).
- **(b) `grep` lets the agent answer absence questions: not supported.** Q015 called `grep` once and then abstained, so it has no owner label and counts as not recovered [5].

## 5. Tuning path
The tuning split has 42 questions. Each revision was decided on agent behaviour only (terminal states, tool calls, validator codes), before any agent run was judged. The table is decision 27's [1], from the three run files.

| | Revision 0 [6] | Revision 1 [7] | Revision 2 (frozen) [8] |
|---|---|---|---|
| Validated / abstained / halted | 29 / 10 / 3 | 25 / 7 / 10 | 35 / 7 / 0 |
| Ended after one `semantic_search` | 31 | 22 | 25 |
| Questions calling `grep` / `read_file` | 1 / 6 | 12 / 14 | 12 / 13 |
| Correct abstentions (unanswerable) | 6/6 | 5/6 | 4/6 |

- **Revision 1** added an investigation-strategy paragraph, because revision 0 behaved like one-shot RAG: 31 of 42 questions ended after a single search.
- **Revision 2** added a citation-matching sentence, because revision 1's 10 halts came from 25 `format` failures. All 25 were mismatches between the bracketed citations in the answer and the citations list.

Correct abstentions fell from 6/6 to 5/6 to 4/6, which is the failure the premortem predicted [9]. Two tuning questions are within the decision 24 noise floor [10]. On the tuning split, decision 26's abstention guard would have failed (4/6 against a floor of 5/6) [5]. On held-out, both unanswerable questions were correctly refused (2/2) [2], but two questions cannot show whether the erosion persists. On tuning, judged correct was 31/36 against RAG's 23/36, with no answers judged incorrect [5].

## 6. Cost and latency (held-out) [2]
| | RAG v1.0 | Agent | Ratio |
|---|---|---|---|
| Cost per question | $0.00101 | $0.00349 | 3.5× |
| Cost per correct answer | $0.00222 | $0.00480 | 2.2× |
| Latency, mean per question | 1.45 s | 3.08 s | — |
| Latency per correct answer | 3.20 s | 4.24 s | — |
| Steps per question, mean (median) | n/a (one call) | 2.9 (3) | — |

The total held-out generation cost was $0.038 for the agent and $0.011 for RAG. The agent judge run cost $0.009 [2], [3], [11]. **Latency scopes differ.** RAG latency covers only the generation call. Agent latency is the whole `run_question` wall clock: model calls, tool execution (including local embedding for `semantic_search`), and backoff. The ratio overstates the agent's extra latency, and both are latencies on one laptop (Apple M5, 16 GB) [3].

## 7. Premortem against result
The premortem [9] was written before any agent code:
- **Recoveries.** It predicted that the agent would recover 1 to 2 of RAG's retrieval failures. The agent recovered 3 questions, 2 of which (Q005, Q006) were retrieval misses, so the prediction held for retrieval failures. The third recovery, Q028, had been partial [2], [4].
- **Cost.** It predicted 3 to 5 times the cost per question. Per question the agent cost 3.5 times as much, within the prediction. Per correct answer it cost about 2.2 times as much, under the premortem's 5× "not worth it" threshold [2].
- **Mechanism.** The premortem expected `read_file` and `grep` to do the work. On held-out, re-searching did most of it (section 3).
- **Abstention erosion.** The premortem predicted it. It appeared on tuning; held-out, with two unanswerable questions, cannot confirm or rule it out (section 5).
- **Controlled failure.** Citing unread lines was triggered by a fixture and caught by the validator. Live, it appeared once (Q015, revision 1), where the validator rejected it and the model corrected itself on the retry [12].

## 8. Prose-refusal review
The owner reviewed the held-out answers of both arms, shuffled together without arm labels, before seeing the agent's judge output (decision 26). The review flagged 2 RAG answers, Q006 and Q028, and 0 agent answers [2]. Neither flagged answer was judged correct (Q006 incorrect, Q028 partial [4]), so the recomputed RAG baseline stayed 5/9 [2].

## 9. Limits
- **Small held-out split:** 9 answerable and 2 unanswerable questions. The paired interval includes zero, and no significance is claimed.
- **One grader and one codebase.**
- **Hosted generation is not bit-reproducible** (decision 21). The noise control flipped rule-based outcomes on 4 tuning questions with no prompt change [10].
- **Revisions were chosen on the tuning split,** so tuning results and sub-claims are optimistic. The held-out run is the unbiased check.
- **Judge calibration.** The judge was calibrated on 15 RAG answers (15/15 agreement) [13], and checked on 17 agent tuning answers: 14/15 in the random sample, plus 2/2 sub-claim additions [5]. The one disagreement is Q017, where the judge said `correct` and the owner said `partial`. That is mild leniency: no answer was judge `correct` but owner `incorrect` [5], [14]. The three agent-only held-out recoveries (Q005, Q006, Q028) were owner-checked after the fact and labelled correct (decision 28; not blind, since the judge's labels were known; results/v2.0-heldout-owner-check.md). The other five correct held-out answers have no owner check. The judge results file marks the agent's held-out labels `uncalibrated` [11].
- **Abstention erosion.** On the tuning split, decision 26's abstention guard would have failed (4/6 against a floor of 5/6) [5]. The held-out guard passed at 2/2, but on only two questions. The abstention guard (at least 1 of 2) fails only if both unanswerable questions are answered, so passing it is weak evidence. The agent's tuning abstentions (4/6) would have failed the decision 24 keep rule (5/6).
- **Noise floor.** The noise floor came from one rerun of the RAG arm and counted rule-based flips, not judged correctness [10]. The agent was run once, and its run-to-run variance is unmeasured.
- **Leakage check.** It matches golden text verbatim, so a paraphrased leak would pass it (decision 1, 2026-12-18 amendment).

## Sources
[1] `docs/decisions.md`, decisions 25 to 27. [2] `results/20261219T004121Z-compareagent-77c024a.json`. [3] `results/20261219T002209Z-agent-ab1b8f3.json`. [4] `docs/RESULTS-v1.0.md` (held-out failure taxonomy; `results/20261218T194058Z-judge-b3194e0.json`, `results/20261218T170531Z-retrieval-b3194e0.json`). [5] `results/20261218T235743Z-compareagent-1c7b510.json`. [6] `results/20261218T223927Z-agent-84bea33.json`. [7] `results/20261218T232107Z-agent-01402fc.json`. [8] `results/20261218T233924Z-agent-f0ccee1.json`. [9] `docs/packet/06-premortem.md`. [10] `results/20261217T032949Z-noise-5fc72cb.json`. [11] `results/20261219T004056Z-judge-77c024a.json`. [12] `docs/packet/evidence/controlled-failure.md`. [13] `results/20261215T023850Z-calibration-8139f26.json`. [14] `results/v2.0-tuning-notes.md`.
