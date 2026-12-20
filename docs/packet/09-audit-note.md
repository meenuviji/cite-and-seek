# 09. Audit note

## Predictions before critique

**Written:** December 20, 2026, by 3:17 PM ET, before any reviewer saw the repository.

Before getting an external critique, these are the areas where I expect my work to be questioned.

1. **Small held-out set.** The held-out set has only 11 questions, of which 9 are answerable. The agent answered 8 of 9 correctly against 5 of 9 for RAG, but that is not enough to say the agent performs better in general: the paired interval for the gain, [−0.07, 0.63], includes zero.

2. **One grader.** I was the only person grading answers, and for some borderline cases I used ChatGPT as a second check before deciding. The judge was checked against my labels on 15 RAG answers and 17 agent tuning answers, but I did not grade the agent's held-out answers, so its held-out correctness scores have no owner check.

3. **Tuning on the same questions.** Both instruction revisions were chosen by looking at agent behaviour on the same 42 tuning questions. I limited myself to two revisions and decided them without seeing judge output, but the final instructions may still suit those questions better than new ones. That makes the tuning results optimistic.

4. **The improvement came through a different mechanism than I predicted.** I expected the agent to recover missing evidence mainly by reading more lines from files. On held-out, two of the three recoveries came from a second semantic search instead. Without a separate experiment that removes one tool at a time, I cannot say which tool contributed most.

5. **Weaker abstention after tuning.** Correct abstentions on the six unanswerable tuning questions fell from 6/6 to 4/6 across the revisions, which would have failed my own abstention guard on tuning. The held-out guard passed at 2/2, but on only two questions. I expect a critic to question whether I should have frozen revision 2 with this known weakness.

---

## Reviewer and method

TODO (after critique): who or what reviewed the project, when, what it was given, and the exact prompt.

## Reviewer's findings

TODO (after critique): each finding quoted with its file, then my judgment, **genuine** or **false positive**, and my reason.

## Predictions against results

TODO (after critique): which of my five predictions the reviewer raised, which it missed, and what it raised that I did not predict.

## Failed cases

TODO (after critique): Q015 (absence question; abstained after one grep), Q024 (abstained in both arms), the v0.3 rejection, the live `--fault grep-only` run that did not trigger the failure, and the tuning abstention decline.

## Gap Account

TODO (after critique): what a reviewer of this kind, an AI reading files, could never check.

## Verdict

TODO (after critique).