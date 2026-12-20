# Sign-off

**Meena Periasamy**  
**December 20, 2026**

## What I checked

### Golden dataset and evaluation integrity

I created the golden questions and verified the expected answers by reading the source code before building the RAG system.

I froze the golden questions and synthetic incidents at `v0.0`.

I ran the golden dataset integrity check before every commit and ran the leakage checks before the tuning and held-out evaluations.

I ran these checks in my own Terminal rather than asking Claude Code to access the restricted evaluation content.

### Owner grading and judge calibration

I reviewed and graded:

- 15 RAG answers for judge calibration.
- 15 randomly sampled agent tuning answers.
- Two additional agent tuning answers related to the specific recovery sub-claim.
- Eight v0.3 answers that changed from abstentions to answers.
- 16 held-out answers for the blind prose-refusal review.

I graded every answer and entered every label myself. For some borderline cases, I used ChatGPT as a second check before deciding; it never saw the judge's labels, and I did not consult the automated judge's verdicts during the blind grading.

The two additional agent tuning questions were kept separate from the random calibration sample.

### Held-out recoveries

Under Decision 28, I checked the three held-out questions that contributed to the agent's improvement over RAG:

- Q005
- Q006
- Q028

I reviewed the answers against their cited source lines.

This was an additional check after seeing the held-out results, not a blind review. I documented the rule for this check before entering my labels.

### Human approval gate

I tested the human approval gate through the live demonstration.

I reviewed the proposed answers, cited source lines, investigation steps and costs before making the gate decisions.

The demonstration covered approval, refusal, deferment and tampering with an approved answer.

I refused SCN-03 because the answer included an unsupported claim about the developer's intention, even though the cited code was relevant.

I also checked that approval and posting were separate actions and that posting was simulated through a local file rather than an external service.

Evidence: `gate-demonstration.md`.

### Fresh-clone testing

I tested the project from a fresh clone with an empty embedding-model cache.

My first attempt failed because the model setup script, `fetch_model.py`, had not been pushed yet, so the clone did not contain it. After pushing it, the fresh-clone tests passed.

The recorded results were:

- 477 tests passed at commit `a970d1b`.
- 497 tests passed at commit `72bce60`.

I kept the original test counts in the historical evidence rather than replacing them with the latest count.

### External review

I reviewed the findings from the external critique and decided which ones were genuine problems and which ones were false positives.

I corrected unsupported claims and inconsistencies in the documentation and recorded the remaining limitations.

Evidence: `09-audit-note.md`.

## How I checked it

I checked the expected answers and proposed responses by reading the relevant source code.

I ran the restricted evaluation checks, grading commands and approval commands in my own Terminal.

I used the decision log to record important experimental rules before running the experiments they applied to.

I reviewed the proposed changes and test results before approving commits.

I also used the commit history, experiment reports, terminal outputs and documentation to check that the final claims matched the actual work.

Where a check was performed but no separate artifact was saved, I recorded it as a human observation rather than claiming that there was a saved record.

## Not checked

There are still parts of the project that I have not independently verified.

- I did not independently grade the other five correct held-out agent answers: Q014, Q025, Q026, Q030 and Q045. Their correctness labels came from the automated judge.
- I did not measure the agent's run-to-run variance on the held-out dataset because the frozen agent was run only once.
- I verified the golden answers by reading the e-commerce API source code, but I did not run the actual API to confirm that every answer matched its runtime behavior.
- I did not compare the agent against a multi-query RAG baseline.
- I did not test the project on Linux or independently verify compatibility with operating systems other than my Mac.
- I did not independently verify the data retention practices of OpenAI, Google or ChatGPT for the requests sent during this project.
- I used ChatGPT as a second check for some borderline grading decisions, but I did not keep a separate record of which labels it was involved in.

These limitations affect how broadly I can interpret the results.

## What I am not claiming

I am not claiming that the agent is better than RAG in general. The nine answerable held-out questions are not enough to establish that.

I am not claiming that the agent's tool-selection strategy caused the improvement. Some of the recovered answers came from repeated semantic search rather than additional file reading.

I am not claiming that valid citations automatically make an answer correct. Citation validation establishes that the agent read the cited lines, but the claims made using those lines still need to be checked.

I am not claiming that the agent is safe to use without a human approval gate. The SCN-03 demonstration showed why human review remains important.

I am also not claiming that passing the held-out abstention guard means the decline in tuning abstention performance has been resolved.

## Signed or withheld

**Signed for the narrow claim only.**

Under the evaluation rules established before the held-out run, the frozen agent answered more held-out questions correctly than the one-shot RAG system on this particular codebase.

I also reviewed the three recovered answers under Decision 28 to check the evidence supporting the observed improvement.

I am comfortable signing off on this limited result and the use of the agent as an internal, human-gated code investigation tool.

I am withholding my sign-off for any broader claim that the agent is generally better than RAG, that its investigation mechanism has been proven to cause the improvement, or that it is safe to use without human review.

**Signed:** Meena Periasamy  
**Date:** December 20, 2026
