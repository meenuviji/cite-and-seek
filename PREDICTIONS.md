# Predictions and outcomes

Predictions I wrote down before the result they predict, in the course template. Each comes from a committed file, named in its "Expected result" line. No prediction recorded a confidence number at the time, so none is given here.

## Before the run — premortem prediction 1: recoveries

Date: 2026-12-16
Question: How many of the RAG baseline's retrieval failures will the agent recover?
Expected result: 1 to 2. Source: [`docs/packet/06-premortem.md`](docs/packet/06-premortem.md#4-what-i-expect-the-result-to-be), section 4, committed in `29da311`, before the agent contract (`84c18bb`) and any agent code.
Confidence and reason: not recorded at the time.

## After the run — append, do not rewrite above

Actual output and evidence path: 3 held-out recoveries (Q005, Q006, Q028). Two of them, Q005 and Q006, were RAG retrieval misses; Q028 had been partial. [`docs/RESULTS-v2.0.md`](docs/RESULTS-v2.0.md#7-premortem-against-result), section 7; `results/20261219T004121Z-compareagent-77c024a.json`.
Difference from prediction: The 2 recovered retrieval failures are inside the predicted range; the third recovery, Q028, was not a retrieval failure.
Prediction held: yes, for retrieval failures, as section 7 of `docs/RESULTS-v2.0.md` states.

## Before the run — premortem prediction 2: cost

Date: 2026-12-16
Question: How much more will the agent cost per question than RAG?
Expected result: 3 to 5 times the cost per question. Source: [`docs/packet/06-premortem.md`](docs/packet/06-premortem.md#4-what-i-expect-the-result-to-be), section 4, committed in `29da311`.
Confidence and reason: not recorded at the time.

## After the run — append, do not rewrite above

Actual output and evidence path: 3.5 times per question ($0.00349 against $0.00101), and about 2.2 times per correct answer ($0.00480 against $0.00222). [`docs/RESULTS-v2.0.md`](docs/RESULTS-v2.0.md#6-cost-and-latency-held-out-2), section 6.
Difference from prediction: None per question, which was inside the range.
Prediction held: yes

## Before the run — audit-note prediction 1: small held-out set

Date: 2026-12-20
Question: Will an external reviewer raise this weakness?
Expected result: Yes. Predicted weakness 1, "Small held-out set". Source: [`docs/packet/09-audit-note.md`](docs/packet/09-audit-note.md#predictions-before-critique), "Predictions before critique", committed in `896bfbc` (2026-12-20, by 3:17 PM ET; the written-time line was corrected in `ac84c47`), before the review's first consequence, decision 28 (`998f66b`, 4:05 PM ET).
Confidence and reason: not recorded at the time.

## After the run — append, do not rewrite above

Actual output and evidence path: Yes, inside findings 1 and 5. [`docs/packet/09-audit-note.md`](docs/packet/09-audit-note.md#predictions-against-results), "Predictions against results", committed in `f8c7c55`.
Difference from prediction: None.
Prediction held: yes

## Before the run — audit-note prediction 2: one grader

Date: 2026-12-20
Question: Will an external reviewer raise this weakness?
Expected result: Yes. Predicted weakness 2, "One grader; no owner check on the agent's held-out answers". Source: [`docs/packet/09-audit-note.md`](docs/packet/09-audit-note.md#predictions-before-critique), "Predictions before critique", committed in `896bfbc` (2026-12-20, by 3:17 PM ET; the written-time line was corrected in `ac84c47`), before the review's first consequence, decision 28 (`998f66b`, 4:05 PM ET).
Confidence and reason: not recorded at the time.

## After the run — append, do not rewrite above

Actual output and evidence path: Yes, as its most serious finding (finding 1), touching exactly the three answers the verdict depends on. [`docs/packet/09-audit-note.md`](docs/packet/09-audit-note.md#predictions-against-results), "Predictions against results", committed in `f8c7c55`.
Difference from prediction: I predicted the weakness, but not that it touched exactly the three answers the verdict depends on.
Prediction held: yes

## Before the run — audit-note prediction 3: tuning on the same questions

Date: 2026-12-20
Question: Will an external reviewer raise this weakness?
Expected result: Yes. Predicted weakness 3, "Tuning on the same questions". Source: [`docs/packet/09-audit-note.md`](docs/packet/09-audit-note.md#predictions-before-critique), "Predictions before critique", committed in `896bfbc` (2026-12-20, by 3:17 PM ET; the written-time line was corrected in `ac84c47`), before the review's first consequence, decision 28 (`998f66b`, 4:05 PM ET).
Confidence and reason: not recorded at the time.

## After the run — append, do not rewrite above

Actual output and evidence path: Yes, more sharply: close to circular for sub-claim (a) (finding 3). [`docs/packet/09-audit-note.md`](docs/packet/09-audit-note.md#predictions-against-results), "Predictions against results", committed in `f8c7c55`.
Difference from prediction: I called it optimistic; the reviewer showed it was close to circular for sub-claim (a).
Prediction held: yes

## Before the run — audit-note prediction 4: mechanism

Date: 2026-12-20
Question: Will an external reviewer raise this weakness?
Expected result: Yes. Predicted weakness 4, "Improvement through a different mechanism than predicted". Source: [`docs/packet/09-audit-note.md`](docs/packet/09-audit-note.md#predictions-before-critique), "Predictions before critique", committed in `896bfbc` (2026-12-20, by 3:17 PM ET; the written-time line was corrected in `ac84c47`), before the review's first consequence, decision 28 (`998f66b`, 4:05 PM ET).
Confidence and reason: not recorded at the time.

## After the run — append, do not rewrite above

Actual output and evidence path: Yes, reframed as a confound between the arms (finding 2). [`docs/packet/09-audit-note.md`](docs/packet/09-audit-note.md#predictions-against-results), "Predictions against results", committed in `f8c7c55`.
Difference from prediction: Reframed as a confound between the arms.
Prediction held: yes

## Before the run — audit-note prediction 5: weaker abstention

Date: 2026-12-20
Question: Will an external reviewer raise this weakness?
Expected result: Yes. Predicted weakness 5, "Weaker abstention after tuning". Source: [`docs/packet/09-audit-note.md`](docs/packet/09-audit-note.md#predictions-before-critique), "Predictions before critique", committed in `896bfbc` (2026-12-20, by 3:17 PM ET; the written-time line was corrected in `ac84c47`), before the review's first consequence, decision 28 (`998f66b`, 4:05 PM ET).
Confidence and reason: not recorded at the time.

## After the run — append, do not rewrite above

Actual output and evidence path: Yes, more sharply: the held-out guard was too weak to fail (finding 4). [`docs/packet/09-audit-note.md`](docs/packet/09-audit-note.md#predictions-against-results), "Predictions against results", committed in `f8c7c55`.
Difference from prediction: The reviewer went further: the held-out guard was too weak to fail.
Prediction held: yes

## Not predicted

The review also raised weaknesses I did not predict; they are listed under "What I did not predict" in the same section. In four of the five predictions the reviewer went further than I had: I had found the right weak areas, but underestimated how much each one weakened the conclusion.
