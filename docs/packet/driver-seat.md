# Driver's seat

**Meena Periasamy**  
**December 20, 2026**

## What Claude did

I used Claude Code throughout the project to help me implement the system, debug issues, run diagnostics and prepare documentation.

Claude Code wrote most of the implementation under my review. This included the RAG pipeline, evaluation harness, agent investigation loop, tools, permission policy, evidence ledger, citation validator and human approval gate.

It also helped implement the tests based on the requirements and contract I had established.

When I encountered errors, Claude helped me understand the possible causes and suggested ways to diagnose them. For example, it helped create the diagnostic that identified the 25 citation mismatches during agent tuning.

Claude also helped draft the decision logs, results documents and final project documentation. I reviewed and changed these drafts when the wording did not accurately represent the evidence or my decisions.

There were also situations where Claude refused to perform an action because it went against the rules I had established for the project. For example, it refused to access restricted evaluation reports and run checks that required access to the golden answers.

I used Claude in chat to help with planning, preparing instructions for Claude Code, reviewing experimental decisions and critiquing drafts.

For some borderline grading cases, I used ChatGPT as a second check before deciding; it never saw the judge's labels.

More details about the AI tools and their contributions are recorded in `SOURCES.md`.

## What I did

### Defined the problem and the evaluation

I decided what problem I wanted Cite & Seek to solve.

I created the golden questions and synthetic incidents, verified the expected answers against the source code and froze the dataset at `v0.0`.

I decided what should count as a correct, partial or incorrect answer and established the evaluation rules.

### Made the experimental decisions

I made the decisions recorded in the decision log, including the preregistrations under Decisions 24, 26 and 28 and the freeze under Decision 27.

I decided to reject v0.3 after it failed the predefined criteria, even though it reduced formal abstentions.

I chose the two agent instruction revisions based on observed behavior and validation failures rather than using the judge's correctness results to choose the prompts.

I decided to freeze revision 2 and document the decline in tuning abstention performance as a limitation.

After completing the held-out evaluation, I decided not to change the agent further.

### Reviewed the answers

I completed the owner grading for the RAG calibration, the agent tuning calibration, the v0.3 abstention-to-answer cases and the held-out prose-refusal review.

For some borderline cases I used ChatGPT as a second check, but I graded every answer and entered every label myself.

I also reviewed the three held-out recoveries under Decision 28 against their cited source lines.

### Made the human approval decisions

I reviewed the proposed answers and evidence during the gate demonstration.

I decided whether to approve, refuse or defer the answers.

For SCN-03, I refused the answer because it described the unauthenticated webhook as intentional without evidence of the developer's intention.

This decision was important because the answer had passed automated citation validation. I still needed to decide whether the actual claim was supported.

### Ran the restricted checks

I ran the golden dataset integrity checks and leakage checks in my own Terminal.

I kept Claude Code away from the restricted golden answers and evaluation reports.

I also ran the fresh-clone tests and worked through the model-cache and setup issues that were discovered.

### Reviewed the final results and documentation

I reviewed the external critique and decided which findings needed changes.

I corrected claims that went beyond the experimental evidence, including the wording about abstention performance and the mechanism behind the agent's improvement.

I completed the frictional notes, audit reflection and final sign-off with AI drafting assistance, reviewing them against my actual experience and the available evidence.

I made the final decision to narrow the project rather than claim that the agent was ready for broader use.

## Why that part stays mine

The parts I wanted to keep under my control were the ones that determined what counted as a successful result.

If I allowed an AI system to create the golden answers, define the success criteria, implement the system, grade its own answers and decide whether it had succeeded, I would have very little independent evidence that the system was actually working.

I was comfortable using Claude to help with implementation because I could define the expected behavior beforehand and check the implementation against the contract and tests.

However, deciding what the tests should measure, what the results mean and whether the evidence supports a claim requires a different kind of judgment.

I also realized that AI can produce an explanation that sounds convincing even when the evidence does not fully support it.

This happened during the experiments and the gate demonstration. It also happened in some of the documentation drafts, where the wording made the results sound stronger than they actually were.

I wanted to be able to identify these problems rather than accepting the output because it sounded correct.

Using AI helped me complete a more complex project than I could have implemented as quickly on my own. At the same time, I still needed to understand the system, review the results and take responsibility for the decisions.

For me, staying in the driver's seat does not mean writing every line of code myself. It means knowing what I am building, why I am building it, what I am testing and what I can actually claim based on the evidence.

The final implementation was AI-assisted, but the project direction, evaluation boundaries, approval decisions and responsibility for the submitted work remained with me.
