# 10. Transfer reflection

**Meena Periasamy**  
**December 20, 2026**

## What I will hand to an agent more readily

### Implementation after defining the requirements

One thing I would continue using AI for is implementation after I have clearly defined what I want the system to do.

For Cite & Seek, I defined and approved the contract, and failing tests were written from it before Claude Code implemented the agent. This made it easier for me to review the implementation because I already knew what behavior I expected.

Instead of asking Claude to build an agent and then trying to understand everything it had built, I had specific requirements for the tools, permissions, evidence ledger, validator, stopping conditions and human approval gate.

I would follow this approach in future projects. I would spend more time defining the requirements and tests myself and then use AI to help with the implementation.

### Repetitive debugging and diagnostics

I would also use AI more readily for tasks such as counting tool calls, identifying error patterns, extracting validator codes and checking repeated failures.

When the agent produced 25 citation format errors, Claude helped me create a diagnostic to understand what was causing them. This was more useful than making another prompt change based on assumptions.

I still had to run certain commands myself because Claude Code was not allowed to access the evaluation reports or golden answers.

I learned that I can use AI to help me design a diagnostic without necessarily giving it access to all the underlying data.

### Reviewing consistency across documents

By the end of the project, I had multiple results files, decision logs, experiment notes, documentation and submission documents.

When I corrected a statement in one file, there were sometimes similar statements in other files that also needed to be corrected.

Claude helped me identify these inconsistencies after the external review.

For future projects, I would ask AI to perform this type of consistency check earlier rather than waiting until the final submission.

## What I will keep practising myself

### Creating the evaluation dataset

I want to continue practising how to design a good evaluation dataset before building a system.

Writing the golden questions and verifying their answers against the source code took a lot of time. However, that process helped me understand the codebase and gave me a better idea of what the system needed to do.

If I had asked the same AI system to create the expected answers, generate the candidate answers and evaluate them, I would have had less confidence in the results.

I want to continue developing my ability to identify meaningful questions, verify expected answers and decide what should count as a correct response.

### Deciding what makes an experiment successful

One of the most important things I learned was to define the success criteria before seeing the results.

I followed this approach when evaluating v0.3, comparing the frozen RAG and agent systems, and conducting the additional owner check under Decision 28.

The v0.3 experiment is a good example. It reduced formal abstentions, which was something I wanted, but it failed the other criteria I had established. I rejected it instead of changing the criteria to make the experiment look successful.

I want to continue practising experimental design because getting a result is not the same as understanding whether that result is meaningful.

### Reading individual failures

I do not want to depend entirely on aggregate metrics to understand how an AI system is performing.

The chunk-boundary problem became clearer when I looked at individual questions that the RAG system could not answer.

The prose-refusal issue became clear when I read the answers that were no longer using the formal abstention marker.

During the gate demonstration, I refused SCN-03 because the answer described the lack of webhook authentication as intentional. The code showed that authentication was missing, but it did not establish the developer's intention.

These were things that I could understand better by reading the actual answers and evidence rather than only looking at evaluation scores.

### Knowing when to stop making changes

After completing the held-out evaluation, I still wanted to improve the agent's efficiency and tool selection.

However, making those changes would mean that the submitted agent was no longer the same agent that I had evaluated.

I decided to keep the frozen version unchanged and document my ideas as future work.

This is something I want to get better at. There will always be another improvement I can make, but I need to know when to stop and report what I have actually tested.

## Ship, narrow, defer or stop: my decision and the evidence for it

**My decision: Narrow.**

I think the agent is worth keeping, but I would not currently ship it as a general-purpose system that claims to perform better than RAG.

On the nine answerable held-out questions, the agent answered eight correctly compared to five for the one-shot RAG system. There were no new incorrect answers, and both held-out guards passed.

I also checked the three recovered answers under Decision 28 to make sure that the improvement was not entirely dependent on the automated judge's grading.

The agent's cost per correct answer was approximately 2.2 times that of RAG. This was below the five-times limit I had established in my premortem.

These results give me a reason to continue working on the agent.

However, there are several reasons why I would not ship it more broadly.

First, the held-out dataset is small, and the confidence interval includes zero. I cannot confidently conclude that the agent would perform better on a larger or different dataset.

Second, I ran the frozen agent only once on the held-out questions. I do not know how consistent the results would be across multiple runs.

Third, the correct abstention rate decreased from 6/6 to 4/6 during tuning. Although the held-out abstention guard passed, there were only two unanswerable held-out questions.

Finally, I expected the agent's ability to read additional source lines to contribute significantly to the improvement. Instead, much of the improvement came from searching again. A simpler and potentially cheaper multi-query RAG system might achieve similar results.

Because of these limitations, I would narrow the agent to an internal tool for investigating questions about a known codebase, with a human reviewing every proposed answer before it is posted or acted upon.

I would keep the human approval gate as a requirement. The SCN-03 incident showed that an answer can pass citation validation and still contain an unsupported claim.

## What would change my decision

### What would make me comfortable shipping it more broadly

I would want to create a larger, fresh held-out dataset and evaluate the agent without changing its instructions based on those questions.

I would also want to run the agent multiple times to understand how stable its performance is.

I would compare it against a multi-query RAG baseline to understand whether the investigation loop is actually providing enough additional value.

I would be more comfortable shipping the agent if the improvement remained consistent, the confidence interval excluded zero and the agent maintained reliable abstention behavior on unanswerable questions.

### What would make me stop

If a simpler multi-query RAG system achieves the same results at a lower cost, I would reconsider whether the additional agent loop is necessary.

I would also stop expanding the agent if its ability to abstain continued to get worse on new unanswerable questions.

I do not want to keep adding complexity just because the project is supposed to be agentic. The additional complexity needs to solve a real problem.

## What I am taking forward

Before this project, I was mainly interested in whether I could build an AI system that produced useful answers.

Now, I am also interested in how I can verify those answers, measure improvements, understand failures and make sure the system operates within the limits I have defined.

I want to continue using AI for implementation and debugging, but I also want to keep developing my own ability to design experiments, evaluate evidence and make technical decisions.

The biggest thing I am taking from this project is that building a more complicated system is not necessarily the same as building a better system. I need evidence to justify the additional complexity.

See also: [Sign-off](sign-off.md) and [Driver's seat](driver-seat.md).
