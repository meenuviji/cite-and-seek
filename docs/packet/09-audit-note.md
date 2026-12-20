# 09. Audit note

## Predictions before critique

**Written:** December 20, 2026, by 3:17 PM ET (committed in `896bfbc`), before any reviewer saw the repository.

Before getting an external critique, these are the areas where I expect my work to be questioned.

1. **Small held-out set.** The held-out set has only 11 questions, of which 9 are answerable. The agent answered 8 of 9 correctly against 5 of 9 for RAG, but that is not enough to say the agent performs better in general: the paired interval for the gain, [−0.07, 0.63], includes zero.

2. **One grader.** I was the only person grading answers, and for some borderline cases I used ChatGPT as a second check before deciding. The judge was checked against my labels on 15 RAG answers and 17 agent tuning answers, but I did not grade the agent's held-out answers, so its held-out correctness scores have no owner check.

3. **Tuning on the same questions.** Both instruction revisions were chosen by looking at agent behaviour on the same 42 tuning questions. I limited myself to two revisions and decided them without seeing judge output, but the final instructions may still suit those questions better than new ones. That makes the tuning results optimistic.

4. **The improvement came through a different mechanism than I predicted.** I expected the agent to recover missing evidence mainly by reading more lines from files. On held-out, two of the three recoveries came from a second semantic search instead. Without a separate experiment that removes one tool at a time, I cannot say which tool contributed most.

5. **Weaker abstention after tuning.** Correct abstentions on the six unanswerable tuning questions fell from 6/6 to 4/6 across the revisions, which would have failed my own abstention guard on tuning. The held-out guard passed at 2/2, but on only two questions. I expect a critic to question whether I should have frozen revision 2 with this known weakness.

---

## Reviewer and method

- **Reviewer:** a new Claude chat with no project, no memory and no access to my planning conversations. It had not seen the project before.
- **When:** December 20, 2026, after the predictions were committed (`896bfbc`, 3:17 PM ET) and before any change it prompted (`998f66b`, 4:05 PM ET).
- **What it was given:** the public repository at `main`, and this prompt:

> You are reviewing a graduate final project critically. The repository is public: https://github.com/meenuviji/cite-and-seek (main branch). Read README.md, docs/RESULTS-v2.0.md, docs/decisions.md (decisions 24 to 27), docs/agent-contract.md, STRANGER-RUN.md, FRICTIONAL.md and every file in docs/packet/. List the 8 most serious weaknesses: claims stronger than the evidence, missing verification, design flaws, reproducibility problems, or documents that contradict each other. For each, quote the exact file and sentence, and say why it is a weakness. Do not praise, and do not summarise the project. If you cannot open a file, say so rather than guessing its contents.

- **What it did:** besides reading, it ran the README's commit-ancestry check (12 of 12 links held) and diffed the agent code between the freeze and the held-out run (no changes). It returned 8 findings, plus 2 smaller ones.

## Reviewer's findings and my judgments

| # | Finding | My judgment | Reason, and what I did |
|---|---|---|---|
| 1 | The verdict rests on unchecked judge labels for exactly the three recoveries (Q005, Q006, Q028), at a gain equal to the threshold. | **Genuine** | One wrong judge label would change "supported" to "inconclusive". I pre-registered a post-hoc check (decision 28, `998f66b`, 4:05 PM), then graded the three myself against the expected facts and the cited lines: all three correct (`c498101`, 4:11 PM). Not blind, since I knew the judge's labels. The gain is +3 under my labels too. |
| 1b | "18/18 ledger-verified citations" cannot catch unsupported claims. | **Genuine** | The ledger proves a cited line was read, not that it supports the claim. SCN-03 at the gate showed this. The metric's description now says so (`72bce60`). |
| 2 | "The only difference" between arms is false: the agent also had tuned instructions, a retry and multiple turns. | **Genuine** | The sentence overclaimed. With no multi-query RAG baseline, I cannot separate tool choice from simply searching more. Corrected in RESULTS (`72bce60`). |
| 3 | The revision-1 instructions were shaped by the sub-claim failures, so tuning support for sub-claim (a) is close to circular. | **Genuine** | The question IDs never entered the prompt, but the revision responded to those questions' behaviour. Tuning support for (a) is not independent evidence; only held-out Q028 is. Corrected in RESULTS and README (`72bce60`). |
| 4 | The abstention guard (at least 1 of 2) can fail only if both unanswerable questions are answered; v0.3 was held to a stricter rule than the agent. | **Genuine** | Passing that guard is weak evidence, and the agent's 4/6 on tuning would have failed the decision 24 rule. Both are now stated beside the guards (`72bce60`). |
| 5 | The noise floor came from the RAG arm and rule-based flips; the agent was never rerun. | **Genuine** | The agent's run-to-run variance is unmeasured, and the verdict comes from one run. Stated in RESULTS limits (`72bce60`). |
| 6a | "Before any agent output was seen" is contradicted: the decision 26 amendment followed dev-set smoke tests. | **Partly genuine** | The original decision 26 (`ec0a2ea`) did precede all live output, but the amendment (`c50ddd1`) followed dev-set outputs; no tuning or held-out output came before it. Narrowed everywhere (`72bce60`). |
| 6b | Commit order proves when files were committed, not when outputs were seen; the blinding is self-reported. | **Genuine** | Correct, and not fixable from the repository. It is in my Gap Account below. |
| 6c | The four-hour timeline makes the blinding implausible. | **False positive** | Working fast is not evidence that the blinding failed. The real issue is 6b, which I accept. |
| 7a | "496 passed" was never observed from a fresh clone. | **Genuine** | It had been observed only in my working tree. I re-ran the fresh-clone test after the corrections (see `fresh-clone.md`). |
| 7b | The stranger run verified little. | **Genuine** | Already disclosed in STRANGER-RUN.md. The README no longer leans on it as verification. |
| 7c | Deleting `reports/` would make the result unauditable. | **Genuine** | I changed the policy: `reports/` and `dev/traces/` are kept archived on my machine, never committed (`72bce60`). |
| 8a | The contract still says "draft, awaiting owner approval". | **Genuine** | Stale. A dated status line now records approval at `84c18bb` (`72bce60`). |
| 8b | 09 and 10 are TODO, and the demo link is a placeholder. | **Timing (true when reviewed)** | True when reviewed: the packet was unfinished. I completed 10-transfer-reflection.md and the demo after this note was committed; see the later commits. |
| — | The prose review was not symmetric: I had seen the RAG arm's judge labels. | **Partly genuine** | Disclosed in decision 26. It changed nothing: both flagged RAG answers were already judged not correct, so the baseline stayed 5/9. |
| — | The leakage check matches golden text verbatim only. | **Genuine** | A paraphrased leak would pass it. Added to the limits (`72bce60`). |

## Predictions against results

| My prediction | Did the reviewer raise it? |
|---|---|
| 1. Small held-out set | Yes, inside findings 1 and 5. |
| 2. No owner check on held-out | **Yes, as its most serious finding.** I predicted the weakness, but not that it touched exactly the three answers the verdict depends on. |
| 3. Tuning on the same questions | Yes, and more sharply: I called it optimistic, the reviewer showed it was close to circular for sub-claim (a). |
| 4. Mechanism differed | Yes, reframed as a confound between the arms (finding 2). |
| 5. Weaker abstention | Yes, more sharply: the held-out guard was too weak to fail. |

**What I did not predict:** that the arms differed in more than tool choice; that the noise floor was never measured for the agent; that my "before any output" wording overstated the timeline; that commit order cannot prove blinding; that 496 was never verified from a clean clone; that my deletion plan would make the result unauditable; the stale contract status; and the verbatim-only leakage check.

All five predictions were raised, but in four of them the reviewer went further than I had. I had found the right weak areas, but underestimated how much each one weakened the conclusion.

## Failed cases

- **Q015 (absence question):** the agent called grep once, then abstained. Sub-claim (b) was not supported.
- **Q024:** abstained in both arms on held-out; neither system answered it.
- **The v0.3 abstention experiment:** rejected by its own preregistered rules (decision 24).
- **The live `--fault grep-only` run:** I tried to force the agent to cite unread lines; it abstained instead. The failure was triggered by a fixture, and it later occurred naturally on Q015 in revision 1.
- **Tuning abstention decline:** 6/6, then 5/6, then 4/6 across revisions; the agent answered Q047 and Q050 instead of abstaining.
- **SCN-03 at the gate:** a validated answer contained an unsupported claim ("intentional"), which only the human gate stopped.

## Gap Account

A reviewer of this kind, an AI reading the public repository, could never check:

- **Whether I actually ran the checks I report:** the integrity checks before each commit and the two leakage checks are my own observations, with no saved output.
- **Whether my grading was blind and careful:** blind owner grading, the prose review and the post-hoc check depend on my process, not on anything in the files.
- **When outputs were seen:** commit order shows when files were committed, not when I first saw a run's results.
- **Whether the golden answers match the code's runtime behaviour:** they were verified by reading the code, never by executing the e-commerce API.
- **Per-question evidence:** traces and answers in `reports/` are not in the repository.
- **What the providers retain:** OpenAI, Google and ChatGPT data handling is provider policy, not verified by me.
- **What the stranger actually did:** STRANGER-RUN.md records his report, not my observation.
- **The SCN-03 kind of error elsewhere:** whether other validated answers contain claims their cited lines don't support; nothing but a human reading each answer can catch that.

## Verdict

The review was useful, and most of it was right. Its most serious finding, that the verdict rested on three unchecked labels, was answerable in minutes, and I answered it with a rule committed before my labels. All three recoveries were correct under my own grading, so the decision 26 verdict, **supported**, stands, with a gain of +3 under the judge's labels and under mine.

**What I fixed:** the owner check (decision 28); wording that overstated the arms' difference, the sub-claim evidence, the guards' strength, the timeline and the citation metric; the stale contract status; the retention policy; and the unverified test count.

**What I could not fix before submission:** the agent was run once, so its variance is unmeasured; there is no multi-query RAG baseline to separate tool choice from searching more; the five other correct held-out answers have no owner check; and the blinding cannot be proven from the repository.

**What this means for the claim:** the agent answered more held-out questions than one-shot RAG under a rule fixed in advance, and I checked the answers that decide it. It does not show that agentic tool choice is the cause, or that the gain would hold on a larger set.