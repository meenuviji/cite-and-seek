# Predictions and outcomes

Predictions I wrote down before the result they predict, each with its source, the commit that recorded it, and the outcome. Every entry comes from a committed file.

## Premortem (written before any agent code)

Source: [`docs/packet/06-premortem.md`](docs/packet/06-premortem.md#4-what-i-expect-the-result-to-be), section 4, committed in `29da311` (2026-12-16), before the agent contract (`84c18bb`) and any agent code.

| Prediction | Outcome | Source of outcome |
|---|---|---|
| The agent recovers **1 to 2** of the RAG baseline's retrieval failures. | **3** held-out recoveries (Q005, Q006, Q028). Two of them, Q005 and Q006, were RAG retrieval misses; Q028 had been partial. | [`docs/RESULTS-v2.0.md`](docs/RESULTS-v2.0.md#7-premortem-against-result), section 7; `results/20261219T004121Z-compareagent-77c024a.json` |
| **3 to 5 times** the cost per question. | **3.5 times** per question ($0.00349 against $0.00101), and about **2.2 times** per correct answer ($0.00480 against $0.00222). | [`docs/RESULTS-v2.0.md`](docs/RESULTS-v2.0.md#6-cost-and-latency-held-out-2), section 6 |

## Audit note (written before the external review)

Source: [`docs/packet/09-audit-note.md`](docs/packet/09-audit-note.md#predictions-before-critique), "Predictions before critique", committed in `896bfbc` (2026-12-20, 15:17 −05:00), before the review's first consequence, decision 28 (`998f66b`, 16:05). The written-time line was corrected in `ac84c47`. The outcomes are from the same file's "Predictions against results", committed in `f8c7c55`.

| # | Predicted weakness | Did the reviewer raise it? |
|---|---|---|
| 1 | Small held-out set | Yes, inside findings 1 and 5. |
| 2 | One grader; no owner check on the agent's held-out answers | Yes, as its most serious finding (finding 1), touching exactly the three answers the verdict depends on. |
| 3 | Tuning on the same questions | Yes, more sharply: close to circular for sub-claim (a) (finding 3). |
| 4 | Improvement through a different mechanism than predicted | Yes, reframed as a confound between the arms (finding 2). |
| 5 | Weaker abstention after tuning | Yes, more sharply: the held-out guard was too weak to fail (finding 4). |
