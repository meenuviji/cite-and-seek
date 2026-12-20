# FRICTIONAL.md — Cite & Seek

**Meena Periasamy | INFO 7375 Final Project**
**Written December 20, 2026**

Entries about events before December 20 are retrospective, written on December 20, 2026, from my decision log, commits, results files and terminal output. Entries dated December 20 were written the same day. A few small mistakes are from my memory and have no separate artifact; those entries say so.

**On AI help:** Claude (in chat and through Claude Code) helped plan the project and wrote most of the implementation under my review; see `SOURCES.md`. I graded every answer and entered every owner label myself. For some borderline cases, I used ChatGPT as a second check before deciding; it never saw the judge's labels.

---

## Phase 1 — Building the RAG system

### 1. Creating the golden dataset before building the system (2026-10) — retrospective, written 2026-12-20

Before writing any retrieval code, I created 53 questions (45 answerable, 8 unanswerable) and 10 synthetic incidents.

I thought writing the questions would be quick. Verifying the answers took much longer. Some questions looked simple, but I had to trace the behaviour across several files.

Claude helped me structure the question format; I verified every answer against the code. I froze the dataset at `v0.0` and checked its integrity before every commit.

The quality of my evaluation depends on the quality of my reference answers. A good evaluation pipeline is worthless if the expected answers are wrong.

Evidence: Decision 1, tag `v0.0`, commit `8cb8348`.

### 2. Changing the generator model (2026-10-14 to 2026-12-10) — retrospective, written 2026-12-20

I started with Claude Haiku 4.5 as the generator and expected to keep it.

The Gemini judge hit its free-tier quota, and later my Anthropic organization was placed on hold, so I could not finish the closed-book run with Haiku. The Haiku results also had 10 format violations out of 15 abstentions, and only 35 of 51 citations were valid.

I tried a local model through Ollama (decision 20), then switched to GPT-5.4 mini (decision 21). The generator interface Claude had helped design let me switch with a flag instead of a rewrite. I kept the Haiku results as a labelled historical run, not comparable with the new ones.

I could not control the API's availability, but I could control how much my system depended on one provider.

Evidence: Decisions 20 and 21, `results/v0.2-summary.md`.

### 3. Confusing Claude Code and my Terminal (2026-12) — retrospective, written 2026-12-20

Several times I pasted instructions meant for Claude Code into my normal Terminal. Once this opened a `quote>` prompt, and I had to cancel the command.

After that, I kept Claude Code and my normal Terminal in separate tabs, and asked for every instruction to say which window it was for.

Evidence: From my memory; no artifact.

### 4. My first closed-book baseline did not measure what I wanted (2026-12-10) — retrospective, written 2026-12-20

- **Tried / expected:** To see how much retrieval contributed, I ran the same model with no retrieved context.
- **What happened:** It abstained on all 36 answerable tuning questions. That looked like a huge gain for RAG, but my closed-book instructions told the model to abstain unless it knew the answer. I was comparing RAG against a model that refused, not measuring what it knew.
- **What I did:** I added a variant that let the model answer from its own knowledge: it got 7 of 36 right, so RAG added 0.44 [0.20, 0.63]. I kept both variants and wrote down what each measures.
- **What Claude or another person contributed:** Claude pointed this out.
- **What I understand now / still do not:** An experiment can run successfully and still be designed wrong. I need to know what a metric represents before using it to support a claim.
- **Evidence and next step:** Evidence: Decision 22. Before comparing two systems, I need to understand what each system is actually being tested on and what the results represent. I applied this later when defining the agent's evaluation criteria and when reviewing the differences between the RAG and agent results after the external critique.

### 5. False positives from the secret scanner (2026-12-10) — retrospective, written 2026-12-20

Gitleaks reported two possible secrets in another repository. Instead of assuming I had leaked credentials, I inspected the flagged lines with sensitive values redacted. Both were `transformers` import lines, so false positives.

Automated security checks are useful, but their output still needs a human look.

Evidence: From my memory; no artifact.

---

## Phase 2 — Evaluating the RAG system

### 6. Running out of Gemini API quota (2026-12-16) — retrospective, written 2026-12-20

I used the free tier for the Gemini judge to keep costs low. The quota ran out mid-evaluation. I also found two `GEMINI_API_KEY` entries in my `.env`.

I removed the duplicate, kept the working key, moved to Tier 1 billing, and documented a $20 worst-case judge cost limit. After this, I watched token usage, estimated costs, and whether failed requests needed rerunning.

API quotas and configuration are part of the system, not something to check only after a failure.

Evidence: Decision 14 amendment. The duplicate key is from my memory; no artifact.

### 7. Calibrating the automated judge (2026-12-14 to 2026-12-15) — retrospective, written 2026-12-20

I did not want to trust the Gemini judge just because it was a language model. I compared its labels against my own grading of 15 answers: correct, partial or incorrect.

This took longer than I expected. Some answers were technically correct but incomplete; others had relevant information without answering the question. I also had to make sure I was grading the right run, because earlier labels sat under an older run's folder.

I recorded the acceptance rule before measuring agreement. The result was 15 of 15, with a Wilson lower bound of 0.80. But only three of my labels were "incorrect", which limits what I can conclude about the judge catching wrong answers.

Judge calibration is not just a high agreement number. What kinds of mistakes are in the sample matters too.

Evidence: Decision 15, `results/20261215T023850Z-calibration-8139f26.json`.

### 8. Understanding why the RAG system abstained (2026-12-10 to 2026-12-16) — retrospective, written 2026-12-20

In v0.2, the system answered 23 of 36 answerable tuning questions correctly, abstained on 8 answerable questions, and correctly abstained on all 6 unanswerable ones.

For five of the false abstentions, the correct file was already in the top five chunks. That made me doubt that better retrieval alone would fix the problem, so I decided to test the abstention instructions before any bigger change.

Evidence: `results/v0.2-summary.md`, Decision 24.

### 9. The v0.3 experiment failed (2026-12-17) — retrospective, written 2026-12-20

For v0.3, I relaxed the abstention instructions, expecting the model to answer more when it had enough evidence for the main part of an answer. I recorded the success criteria before running it.

False abstentions went from 8/36 to 0/36, which looked promising. But incorrect answers rose to 8/36, and correct abstentions on unanswerable questions fell to 2/6.

I graded all eight answers that had switched from abstaining to answering: 1 correct, 2 partial, 5 incorrect. Five of them were still refusals, written in ordinary sentences without the `ABSTAIN` marker. For example, the Q033 answer said the retrieved chunks did not show the `ALLOWED_TRANSITIONS` mapping, so it could not determine the valid transitions. The system counted that as an answer.

I rejected v0.3 because it failed the predefined correctness and unanswerable-question rules.

Fewer abstentions is not an improvement if what replaces them is wrong. I have to look at what replaced them.

Evidence: Decision 24, `results/v0.3-summary.md`, tag `v0.3`.

### 10. The same prompt did not always give the same result (2026-12-17) — retrospective, written 2026-12-20

As a noise control, I reran the unchanged baseline prompt. Four questions changed their abstention behaviour with nothing changed.

I had a fixed model snapshot and temperature zero, so I expected more consistency. Now I treat a difference of one or two questions as possibly noise.

Reproducibility does not have to mean identical outputs, but I need to record the model, settings and run conditions, and keep my conclusions proportionate.

Evidence: Decision 24, `results/20261217T032949Z-noise-5fc72cb.json`.

### 11. Discovering the chunk-boundary problem (2026-12-17) — retrospective, written 2026-12-20

Reading failed answers one by one, I noticed that some needed information just outside the retrieved chunk. Q009, Q021, Q033 and Q034 needed `ALLOWED_TRANSITIONS` or `get_current_user`. The model sometimes had the right file but not the exact lines.

The retrieval metrics alone did not show this. Retrieving the right file is not the same as retrieving enough evidence. This became one reason the agent can search again and read more lines of a file.

Evidence: Decision 26, `docs/RESULTS-v1.0.md`.

---

## Phase 3 — Moving from RAG to an agent

### 12. Realizing my project was not agentic (2026-12-17) — retrospective, written 2026-12-20

- **Tried / expected:** I compared my system against the final project requirements.
- **What happened:** I realized it was a single-pass RAG pipeline: retrieve, generate, return. It had no investigation loop, no tools under a permission policy, no proper stopping mechanism, and no human gate.
- **What I did:** I decided not to throw away the RAG system: I froze it as v1.0 and used it as the baseline for a new evidence-gated investigation agent. I considered LangGraph, an MCP server and a grep-only agent, and decided against them to keep the implementation testable and the comparison with RAG clear.
- **What Claude or another person contributed:** Claude helped me map the gaps.
- **What I understand now / still do not:** This gave me a clearer research question: does letting the model investigate help it answer questions that single-pass retrieval cannot?
- **Evidence and next step:** Evidence: `docs/packet/06-premortem.md`; commits `29da311`, `84c18bb`, `cf1e581`. Before starting the agent implementation, I decided to write down how I expected the agent to fail. I then defined the agent's contract and created failing tests before asking Claude to implement it. I wanted to have clear expectations of the system before building it rather than deciding what was acceptable after seeing the implementation.

### 13. Writing the premortem before building the agent (2026-12-17) — retrospective, written 2026-12-20

Before any agent code, I wrote down how it could fail. The main predicted failures were:

- citing lines it had never read;
- citations that are valid but do not support the claim, which code cannot catch;
- the judge scoring agent answers differently from RAG answers, since it was calibrated only on RAG;
- tests passing on fixtures while the live model fails;
- an inconclusive result, given only 11 held-out questions;
- the human gate becoming a rubber stamp.

I also predicted the agent would recover 1 to 2 of the target failures at 3 to 5 times the cost per question, and wrote down what would make me call it not worth it.

This made me treat the agent as a system that would make mistakes, not assume the model would follow instructions.

Evidence: `docs/packet/06-premortem.md`, commit `29da311`.

### 14. Contract and tests before the implementation (2026-12-18) — retrospective, written 2026-12-20

I wanted the agent's behaviour defined before Claude implemented it. The agent could use semantic search, grep and file reading on the approved corpus, and could propose an answer or abstain, but never post directly. The contract also set limits for tool calls, cost, file access and stopping.

The contract was drafted with Claude and approved by me before any code. Claude Code then wrote failing tests from it, and I reviewed them, before any implementation. Some test fixtures needed corrections later, but I did not change the contract to make the implementation pass.

Having the tests first gave me something concrete to check Claude's implementation against, instead of only asking whether the code looked right.

Evidence: Commits `84c18bb` (contract), `cf1e581` (failing tests), `dd44f51` (fixture fixes), `3784471` (first implementation).

### 15. Keeping the evidence ledger outside the model (2026-12-18) — retrospective, written 2026-12-20

The model should not decide for itself whether it had read a line. An evidence ledger records what the agent accessed. Semantic search and file reading count as reading; a grep hit only shows a line exists. The validator checks that every citation falls inside a range the ledger recorded as read.

A citation can look valid while pointing at something the model never read. Citation format, citation validity and factual correctness are three different things.

Evidence: `docs/agent-contract.md`, validator tests, `docs/packet/05-gates.md`.

### 16. Claude Code refused to run the leakage check (2026-12-18) — retrospective, written 2026-12-20

When I asked Claude Code to run the leakage check, it refused, because I had restricted its access to the evaluation questions and answers. That was the correct behaviour, even though I had to run it myself.

I ran it in my normal Terminal: zero matches, PASS. I repeated it before tuning and before the held-out run.

A restriction only works if I respect it when it is inconvenient.

Evidence: Decision 1 amendment, commit `5e0fad6`, `docs/packet/05-gates.md`.

### 17. My first controlled failure did not happen (2026-12-18) — retrospective, written 2026-12-20

I wanted to show that the agent rejects citations to unread lines. I ran `--fault grep-only`, expecting the model to cite lines it had not read. Instead, it abstained.

The system behaved safely, but the failure I wanted to show did not happen. The deterministic test fixture did produce the invalid citation, and the validator rejected it. I kept the two results separate, and did not describe the live run as a reproduction of the failure.

I cannot make a language model produce a particular mistake on demand; a fixture is the reliable trigger.

Evidence: Commit `cf1cd0c`, `docs/packet/evidence/controlled-failure.md`.

### 18. Claude Code starting in auto mode (2026-12) — retrospective, written 2026-12-20

Several times Claude Code opened in auto mode when I wanted to review changes manually. I started checking the status bar before sending anything, and switched to manual mode with Shift+Tab.

This mattered most during evaluation, when I did not want an automatic change to touch the frozen instructions or the evaluation data.

Evidence: From my memory; no artifact.

---

## Phase 4 — Agent tuning and evaluation

### 19. The first agent behaved like normal RAG (2026-12-18) — retrospective, written 2026-12-20

I expected the agent to use its extra tools when the first search was not enough. In revision 0, 31 of 42 tuning questions ended after a single semantic search, grep was used on only one question, and Q015 abstained without trying grep.

I added a general investigation strategy in revision 1, decided on tool-use behaviour only, without seeing any judge results.

Giving a model tools does not mean it knows when to use them.

Evidence: Decision 26 revision log, commit `32881b0`.

### 20. Getting diagnostics without breaking the access rules (2026-12-18) — retrospective, written 2026-12-20

Claude Code could not read `reports/`, which holds evaluation details. To understand the validator failures, Claude gave me a command to run in my own Terminal.

Twice I sent Claude Code my instruction with the placeholder still in it, instead of the actual output. Long commands also broke when I copied them, because the terminal had wrapped the lines. I started sending the raw output as its own message, and checking that commands were on one line.

Claude suggested recording the validator's verdict codes in the results file, so later runs would not need this step.

Evidence: Commit `02e720a`. The copying mistakes are from my memory; no artifact.

### 21. Revision 1 investigated more but broke citation format (2026-12-18) — retrospective, written 2026-12-20

Revision 1 raised grep use from one question to 12. But 10 questions halted, with 25 format failures.

I did not want to spend my last allowed revision without knowing the cause. A diagnostic that re-ran each format check showed all 25 were mismatches between the citations in the answer text and the separate citations list. The agent was finding the evidence but not listing its citations consistently.

I fixed the citation instructions instead of loosening the validator. Loosening it would have made the system easier to pass without solving the problem.

Evidence: Decision 26 revision log, commit `895fe66`.

### 22. The unread-citation failure happened naturally (2026-12-18) — retrospective, written 2026-12-20

My forced attempt had not worked, but in the revision-1 tuning run, Q015's first proposed answer cited lines the agent had not read. The validator rejected it as `not_read`, and the model corrected it on the retry.

This was the exact failure my premortem predicted. The model produced the citation; the code decided whether it was allowed.

Evidence: `docs/packet/evidence/controlled-failure.md`, commit `22b0d3e`.

### 23. Freezing revision 2 even though it was not perfect (2026-12-18) — retrospective, written 2026-12-20

Revision 2 removed all halts. But correct abstentions on the six unanswerable tuning questions fell across the revisions: 6/6, then 5/6, then 4/6.

Revision 0 barely used the tools; revision 2 investigated more but abstained worse. I had limited myself to two revisions, so I froze revision 2 and recorded the abstention decline as a named risk, instead of tuning until the numbers looked good.

The frozen agent was not the best possible agent. It was the one I reached under the rules I had set.

Evidence: Decision 27, commit `1c7b510`.

### 24. Grading the agent's answers (2026-12-18) — retrospective, written 2026-12-20

I graded a random sample of 15 agent answers from the final tuning run, without seeing the judge's labels. Several were questions that had defeated the RAG system.

My labels for the random sample were 14 correct and 1 partial. I also graded two extra sub-claim questions, kept separate because they were chosen on purpose; both were correct.

The partial was Q017, about product cache TTL: the main explanation was right, but some expected configuration details were missing. The judge marked it correct, so it was slightly more lenient than me.

No answer was judged correct when I had judged it incorrect. But there were no answers I labelled incorrect in this sample, so this does not show that the judge can catch wrong agent answers.

Evidence: `results/v2.0-tuning-notes.md`, `results/20261218T235743Z-compareagent-1c7b510.json`.

### 25. The code would not let me run the held-out evaluation (2026-12-18) — retrospective, written 2026-12-20

Before the freeze, the code had been written to refuse `--final` deliberately. When I was ready for the held-out run, that refusal was still there.

Instead of just deleting it, I added an amendment to decision 27 and a check that allows the held-out run exactly once. I confirmed that only the runner and its tests changed, and that the frozen instructions' hash had not.

Removing a safeguard without a replacement would have weakened the evaluation.

Evidence: Commits `60f5e4c`, `d99cc49`.

### 26. An old PASS was not enough (2026-12-18) — retrospective, written 2026-12-20

I once pasted my whole terminal scrollback into Claude Code as proof the integrity check had passed. Claude Code pointed out that the PASS in it was from before the latest changes. I reran the check fresh in a separate tab and sent only the result.

After that, I ran `git diff --quiet v0.0 -- evaluation/questions evaluation/synthetic_incidents && echo PASS || echo FAIL` immediately before each commit.

A previous PASS does not prove the current state is unchanged.

Evidence: From my memory; no artifact.

### 27. Reviewing prose refusals before seeing the held-out judge results (2026-12-18) — retrospective, written 2026-12-20

v0.3 had shown me that an answer can refuse in ordinary language. So the final comparison included a blind prose-refusal review: 16 answers from both held-out runs, shuffled, with no labels showing which system wrote them.

This was not correctness grading. An answer can be incomplete without being a refusal. One answer named the configuration variable for the JWT signing algorithm but said the chunks did not contain its default value; I marked it a prose refusal. Another gave the JWT expiry configuration field without the number of minutes; I marked it a non-refusal, because it did not say the evidence was insufficient.

During the review, I accidentally pasted question text into the grading prompt. I cancelled and restarted; my earlier labels were saved, and I continued from where I stopped.

Final result: 14 non-refusals and 2 prose refusals, 16 of 16 done, before any agent held-out judge results existed. When the arms were revealed, both refusals were from the RAG system.

Evidence: Decision 26, `results/20261219T004121Z-compareagent-77c024a.json`.

### 28. The held-out result was not what I expected (2026-12-18) — retrospective, written 2026-12-20

On held-out, the agent answered 8 of 9 answerable questions correctly, against 5 of 9 for RAG, with no questions lost and both guards passing. The interval for the gain was [−0.07, 0.63], which includes zero.

I had expected `read_file` to drive the recoveries, because of the chunk-boundary problem. Instead, Q005 and Q006 were recovered by a second semantic search; only Q028 used `read_file`.

I reported the re-searching as an observation, not a proven mechanism. The result met my preregistered rule, but the sample is too small to claim the agent is better than RAG in general.

Evidence: Commit `34a3290`, `docs/RESULTS-v2.0.md`.

### 29. The agent did not investigate deeply on every question (2026-12-18) — retrospective, written 2026-12-20

The held-out run finished all 11 questions: eight answers, three abstentions, no halts. It used 13 semantic searches, 5 grep calls and 3 file reads, about 2.9 steps per question; four questions ended after one search. It cost about $0.038 in total, with an average latency of about 3.1 seconds.

The agent does not need every tool for every question. But I cannot claim it always investigates deeply just because it can.

Evidence: `results/20261219T002209Z-agent-ab1b8f3.json`.

### 30. The v2.0 tag on the wrong commit (2026-12-18) — retrospective, written 2026-12-20

When merging v2.0, the merge command failed, because `git merge` does not read its message from standard input. The tag command ran anyway and put `v2.0` on the old main (`a66e34b`). Claude Code deleted the local tag, redid the merge, and tagged the merge commit `2c4d654` before anything was pushed, so the remote never had the wrong tag.

Checking before pushing caught it.

Evidence: From my memory; the tag now points at `2c4d654`.

---

## Phase 5 — Write-up and submission

### 31. A results draft that claimed too much (2026-12-19) — retrospective, written 2026-12-20

The first draft of `RESULTS-v2.0.md` said the abstention decline "did not recur" on held-out. With only two unanswerable held-out questions, that cannot be shown. I rewrote it, added a summary paragraph that states the caveats, and put the tuning-guard failure in Limits.

Evidence: Commit `5007210`.

### 32. Claude Code stopped with a 403 error (2026-12-19) — retrospective, written 2026-12-20

- **Tried / expected:** I was working on the final results and documentation in Claude Code. I expected to continue using the same session without any issues.
- **What happened:** Claude Code suddenly returned a 403 error saying that my role did not include access to the feature.
- **What I did:** I exited Claude Code and restarted the session. It started working again, and I was able to continue.
- **What Claude or another person contributed:** I handled this issue myself by restarting the session.
- **What I understand now / still do not understand:** Sometimes the tools I depend on can stop working for reasons that have nothing to do with my code. I still do not know exactly what caused the 403 error, but restarting the session resolved it.
- **Evidence and next step:** Evidence: from my memory, December 19, 2026; no separate artifact. I want to commit my work regularly after reviewing the changes and running the required checks. If Claude Code stops working again, I should still be able to continue editing the files manually and using Git without depending on the AI session.

### 33. Deciding not to change the agent after the held-out run (2026-12-19) — retrospective, written 2026-12-20

I wanted to make the agent more efficient before writing the documentation. I decided against it: the held-out set had been used once, so any change would mean the code I submit is not the code I evaluated, and I could not test it honestly again. I recorded the ideas as v2.1 next steps instead.

Evidence: README "Next steps", decision 27.

### 34. The live gate demonstration (2026-12-20)

I demonstrated the human gate with four synthetic incidents: approve, refuse, defer, and an approved answer that I then changed by one character. I did the cases in a different order than planned and skipped "refuse" at first. The planned tamper edit had been written from printed text, so I added a check that it actually changed the file before trying to post.

I refused SCN-03 because the answer called the unauthenticated webhook endpoint "intentional", and the cited code shows only that authentication is absent, not why. The tampered answer was refused on a SHA-256 mismatch. Claude Code refused to write the evidence file until I gave it my actual terminal output.

Evidence: Commit `377a95c`, `docs/packet/evidence/gate-demonstration.md`.

### 35. A fresh clone could not start (2026-12-20)

The agent loads its embedding model offline, so a machine that had never downloaded it would fail. I chose a setup script that downloads the model once and fails loudly if the version differs from the one the evaluation used.

My first fresh-clone test failed because the script was not yet pushed: a clone only contains what is on GitHub. I also left `HF_HOME` set in that Terminal tab and had to unset it. The second attempt passed 477 tests from an empty cache.

Evidence: Commits `a970d1b`, `6a5813a`, `db357df`.

### 36. The stranger run (2026-12-20)

The README still described only the v0.2 RAG system, so I rewrote it first. My friend Sreevarshan ran the project from the README on his own and reported back by message. He summarized it as built "to show the agent does better", which is stronger than my evidence supports. He did not report the test output, and uv was already installed on his machine.

I moved the caveat into the README's first sentence, explained what the setup script downloads, and recorded what he did not report instead of filling it in.

Evidence: Commits `f46e4d4`, `6969010`, `STRANGER-RUN.md`.

### 37. Gaps in the packet drafts (2026-12-20)

The packet drafts said the integrity and leakage checks were "not recorded", because nothing in the repository showed them. I recorded them as my own observations. The test count had changed from 477 to 496 with the new link-check test; I updated it in the README and the artifact document, but kept 477 in the fresh-clone and stranger-run evidence, because that was the count when those runs happened. I also corrected the README from "before every push" to "before every commit", which is what I actually did.

Evidence: Commit `9e77be6`.

### 38. Three runs of the Frictional audit (2026-12-20)

- **Tried / expected:** I ran the Frictional audit tool on this repository three times.
- **What happened:** Run 1, on `f8c7c55`, flagged a missing LICENSE and three entries with blank rubric rows, and found no retrospective markers. Run 2, on `4c7fd7d`, found those fixes and flagged the template fields of `VERIFICATION.md` and `PREDICTIONS.md`. The tool cannot score Y1, Y3, Y6 and Y7, because they need course data, and I skipped `--run` because Docker is not set up. Run 3 (on the run-2 fixes commit, `919a1a9`) left one suggestion: record confidence as a number before each run.
- **What I did:** After run 1, I added the LICENSE, the README headings, ISO dates and retrospective markers, `PREDICTIONS.md` and `VERIFICATION.md`. After run 2, I reformatted `VERIFICATION.md` and `PREDICTIONS.md` into the template fields.
- **What Claude or another person contributed:** Claude Code found the template fields in the tool's code and drafted the edits from my instructions.
- **What I understand now / still do not:** Making my work correct and making it checkable by someone else are different jobs: the audit found no errors in my results, but several places where a reader could not verify them, like missing template fields and dates it could not read. I still do not know how much a reviewer weighs these structured fields against the content itself.
- **Evidence and next step:** Evidence: commits `f8c7c55` (run 1), `4c7fd7d` (run 2) and `919a1a9` (the run-2 fixes, audited by run 3). Next, I commit them after my integrity check, as for every commit. I did not add confidence numbers to PREDICTIONS.md afterwards: my predictions were made without them, and writing numbers now would invent a prediction after seeing the result. Next time I will record a numeric confidence before each run.

---

## What I accepted, changed or rejected from Claude

- **Accepted:** the pinned model download instead of a plain download command; recording verdict codes in the results file; the once-only held-out check; keeping 477 in historical evidence.
- **Changed:** the results draft's overclaim; "untested mechanism" in the README, reworded because the mechanism was tested on tuning; "the owner" replaced with my name in the credits.
- **Rejected:** loosening the validator instead of fixing the citation instructions; changing the agent after the held-out run.
- **Corrected by Claude, and accepted:** I asked for the Q015 verdict codes to be labelled "owner-extracted"; Claude Code pointed out they came from the results file the harness wrote.

## Still unresolved

- Why correct abstentions declined on tuning (6/6 to 4/6) but not on held-out, where only two questions cannot tell me whether the decline is real.
- Whether the judge would agree with me on all of the agent's held-out answers. I owner-checked the three held-out recoveries (Q005, Q006, Q028) after the fact (decision 28); the other five correct held-out answers were not checked.
- Whether the re-searching that recovered Q005 and Q006 would hold up on a larger, fresh held-out set.
- Whether valid citations always support the claim they are attached to: nothing in the system checks that except the human gate.