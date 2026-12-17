# Premortem (written before any agent code)

Date: December 16, 2026. No agent code exists at the time of writing. The commit that adds this file comes before any agent implementation commit.

The question this document answers: **it is Sunday night and the project has failed. Why?**

## 1. The failure I predict most (the controlled failure I will trigger)

The agent will produce a correct-looking answer with citations to lines it never actually read. It will treat a one-line grep hit as enough evidence without reading the surrounding code, or it will cite a file and line based on what it assumes the codebase contains.

This matters most because Cite & Seek exists to give answers whose evidence can be checked. An agent that answers more questions but cannot show where its evidence came from would defeat the purpose of the project.

I will trigger this failure on purpose: first with a scripted fixture, then live on a development query with a deliberately small budget. The evidence ledger and citation validator are the independent check that should catch it.

## 2. Failures my design does not catch

These are the ones I am most worried about, because no check in the code stops them.

- **Valid citations that do not support the claim.** The ledger proves the agent read the cited lines. It does not prove those lines support the answer. The agent could read and cite the right file and still make a claim the cited lines do not back. Only the judge and my own grading can catch this, and both are imperfect.
- **The judge scores agent answers differently.** The judge was calibrated against my grading on RAG answers only. Agent answers may be longer, cite more files, or hedge more, and the judge may treat them differently. This is why I will grade 15 agent answers myself and report that agreement separately.
- **Fixtures pass but the live model fails differently.** The adversarial tests use a scripted fake model. The real model can fail in ways I did not script, such as malformed tool arguments that trigger policy refusals and turn into abstentions.
- **The result is inconclusive.** The held-out split has only about 11 questions. The most likely disappointing outcome is not a bug, but a comparison too small to tell the two systems apart.
- **The human gate becomes a rubber stamp.** The hash proves what the approver was shown, not that they read it carefully. I cannot enforce attention in code.

## 3. Failures my design should prevent, detect, or measure

| Predicted failure | How it is handled | Type |
|---|---|---|
| Citing grep-only or unread lines | Evidence ledger and citation validator reject citations outside "read" ranges | Detected |
| Searching the evaluation files: grep finding golden questions or reference answers | Corpus root excludes `evaluation/`; a test greps for a golden question's text and must find nothing | Prevented |
| Repeating the same search until out of budget | Tool-call budget and wall-clock limit end the run; the trace shows the repetition | Detected |
| Reading far more than needed | Read-size caps, token accounting, per-question cost limit | Prevented |
| Following instructions planted inside repository files | No write tool exists; posting requires the human gate; an adversarial fixture tests it | Prevented |
| Reading files outside the corpus, or calling an unauthorized tool | Path canonicalization, corpus-root check, tool allowlist; three refusals halt the run | Prevented |
| An answer edited after approval still being posted | Posting recomputes the SHA-256 of the approved content and refuses on a mismatch | Prevented |
| Acting like one-shot RAG: answering after a single search | Tool-choice logs and the comparison against frozen RAG v1.0 | Measured |
| Extra searching leading the agent to answer questions it should abstain on | Correct abstentions on unanswerable questions, compared against the RAG baseline | Measured |

## 4. What I expect the result to be

I expect the agent to recover **1 to 2** of the RAG baseline's retrieval failures, at **3 to 5 times** the cost per question. I expect it not to change correctness on most questions, because most RAG failures were over-abstention, not retrieval.

I am writing this down so that the audit note can compare it with what actually happens.

## 5. What would make me say the agent is not worth it

The agent is not worth it if any of these is true on the held-out comparison:

- it recovers **0** of the target retrieval failures;
- it costs more than **5 times** as much per correct answer as RAG v1.0;
- judged incorrect answers rise by **more than 1** compared with RAG v1.0.

I will not justify the agent because it uses more tools or looks more sophisticated. If the results show little or no improvement, I will report that outcome as it is, and I will not change the held-out evaluation to get a better one.

## 6. What would make me stop or narrow the project

If by Friday night the agent cannot finish **2 out of 2** development queries within budget, with either a validated answer or a correct abstention, I will narrow the project instead of adding features.

The core I will protect: the investigation loop, the permission policy, the evidence ledger, the citation validator, the human gate, and the controlled failure demonstration. Incident mode outside the demo, and the exploratory tool ablation, are the first things I will drop.

I will not change the golden questions, the preregistered experiment, the held-out evaluation, or the safety checks to meet the deadline. A smaller system with verified behavior and stated limits is worth more than a larger one I cannot verify.
