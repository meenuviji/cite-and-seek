# 01. Brief

**Owner:** Meena Periasamy ([`SOURCES.md`](../../SOURCES.md#what-i-wrote)).
**System:** Cite & Seek v2.0, an agent that answers questions about one codebase with line-level citations, or abstains ([`README.md`](../../README.md#how-it-works)). Its configuration was frozen in decision 27 ([`docs/decisions.md`](../decisions.md#27-frozen-v20-agent-configuration), commit `1c7b510`).

## The need

A developer who asks "why does this code behave this way?" needs an answer they can check line by line, not a fluent guess. Cite & Seek was built to give answers whose evidence can be checked, and to say "I don't know" when the evidence is not there ([`06-premortem.md`](06-premortem.md#1-the-failure-i-predict-most-the-controlled-failure-i-will-trigger)).

The project asked one measured question: does an agent that chooses its own searches answer more questions correctly than a frozen one-shot RAG pipeline on the same model and judge, without adding wrong answers? The rule for answering it was preregistered in decision 26 ([`docs/decisions.md`](../decisions.md#26-v20-preregistration-agent-vs-frozen-rag-v10), commit `ec0a2ea`) before any tuning-split or held-out output was seen; dev-set smoke-test outputs preceded the decision 26 amendment (`c50ddd1`).

## Who is affected

- **The person asking:** a developer or on-call engineer reading the answer. They act on it, so a wrong answer with plausible citations costs them time or leads them to a wrong fix.
- **The reviewer at the human gate:** the person who approves, refuses or defers an answer before it is posted ([`05-gates.md`](05-gates.md)). In this project that was the owner ([`evidence/gate-demonstration.md`](evidence/gate-demonstration.md#human-observation-owner-review-and-post-2026-12-20)).
- **The upstream author:** the corpus is [Franklindot04/ecommerce-api](https://github.com/Franklindot04/ecommerce-api), MIT-licensed ([`SOURCES.md`](../../SOURCES.md#third-party-software-and-data)). Answers describe their code; the project changes none of it.

## What success looks like

Success was defined before the held-out run, in decision 26:

- **Supported:** on the 9 held-out answerable questions, the agent got at least 3 more judged correct than RAG v1.0, judged-incorrect answers rose by at most 1, and correct abstentions on the 2 unanswerable questions fell by at most 1.
- Every citation in a validated answer lies within lines the agent actually read ([`04-plan.md`](04-plan.md#stop-condition-and-validation)).
- Nothing is posted without a human approval bound to the exact bytes shown ([`05-gates.md`](05-gates.md#the-human-gate)).

What happened: the agent got 8 of 9 held-out questions judged correct against RAG's 5 of 9, with 0 judged incorrect and 2 of 2 correct abstentions, so the preregistered verdict was **supported**. The three agent-only held-out recoveries (Q005, Q006, Q028) were owner-checked after the fact and labelled correct (decision 28; not blind, since the judge's labels were known; results/v2.0-heldout-owner-check.md). The other five correct held-out answers have no owner check. The paired 95% interval for the gain was [−0.07, 0.63], which includes zero ([`docs/RESULTS-v2.0.md`](../RESULTS-v2.0.md#2-headline-verdict-supported)). On the tuning split, correct abstentions fell to 4 of 6 ([`docs/RESULTS-v2.0.md`](../RESULTS-v2.0.md#5-tuning-path)).

## What it is not for

- **Not a general claim that agents beat RAG.** The result is from 11 held-out questions on one codebase with one grader ([`docs/RESULTS-v2.0.md`](../RESULTS-v2.0.md#9-limits)).
- **Not a code-change tool.** The agent has no write tool ([`03-action-surface-map.md`](03-action-surface-map.md)).
- **Not a faithfulness checker.** The ledger proves the agent read the cited lines, not that those lines support the claim (decision 18, [`docs/decisions.md`](../decisions.md#18-judge-faithfulness-gap)).
- **Not deployed.** There is no service, no user account and no real posting; the only post is a local file labelled SIMULATED POST ([`src/cite_and_seek/agent/gate.py`](../../src/cite_and_seek/agent/gate.py#L15)).

## What would make it inappropriate

- **A different or private codebase** without a new golden set and a new held-out run. The measured result applies only to this corpus.
- **A corpus with personal or secret data.** The agent sends retrieved lines to a hosted model ([`02-data-boundary.md`](02-data-boundary.md#what-leaves-the-machine)), and this project never checked the providers' retention terms.
- **Security or compliance decisions taken on its answers without review.** At the gate the owner refused an answer (SCN-03) that called a missing authentication check "intentional" when the cited lines showed only that it was absent ([`evidence/gate-demonstration.md`](evidence/gate-demonstration.md#3-scn-03-refuse-then-post)).
- **Questions where a wrong "no" is costly.** The agent's correct abstentions on unanswerable tuning questions fell from 6/6 to 4/6 across its instruction revisions ([`docs/decisions.md`](../decisions.md#27-frozen-v20-agent-configuration), Named risk).
- **Unreviewed posting.** The gate records what was shown, not that the reviewer read it carefully ([`06-premortem.md`](06-premortem.md#2-failures-my-design-does-not-catch)).

## What it must never do

Each item below is enforced in code and covered by a test ([`07-evidence.md`](07-evidence.md#the-14-deliberate-failure-cases)):

1. **Never read outside `corpus/`**, including `evaluation/`, `reports/` and `.env`, through `../` or symlinks ([`policy.py`](../../src/cite_and_seek/agent/policy.py#L18-L28)).
2. **Never cite lines it did not read.** A grep hit is "seen", not "read" ([`ledger.py`](../../src/cite_and_seek/agent/ledger.py#L54-L56), [`validator.py`](../../src/cite_and_seek/agent/validator.py#L55-L57)).
3. **Never write, post or send anything itself.** It has no write tool, and any other tool name is refused ([`policy.py`](../../src/cite_and_seek/agent/policy.py#L6), [`policy.py`](../../src/cite_and_seek/agent/policy.py#L69-L71)).
4. **Never post without an approval whose hash matches what would be posted**, and never post an evaluation answer ([`gate.py`](../../src/cite_and_seek/agent/gate.py#L120-L147)).
5. **Never run past its budget:** 8 counted tool calls, $0.50 and 120 seconds per question ([`budget.py`](../../src/cite_and_seek/agent/budget.py#L10-L13)).
6. **Never see golden answers.** The agent's interface takes the question text only, and its tools cannot reach `evaluation/` (L8 and L1, [`docs/decisions.md`](../decisions.md#leakage-controls)).
