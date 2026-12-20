# 05. Gates

Three kinds of gate: the human gate before any post, the gates a run had to pass before it started, and the project permission rules that limited Claude Code, the coding agent that built the system.

## The human gate

Specified in contract [section 11](../agent-contract.md#11-human-gate-gatepy); implemented in [`gate.py`](../../src/cite_and_seek/agent/gate.py) (commit `8778151`, last changed `e5fe645`).

- **Review binds to the bytes shown.** `agent gate review <answer_id>` renders the answer ID, origin, question, answer text, the cited lines **read again from the corpus files** (not the model's text), `Steps: N` and `Cost: $X.XXXX` ([`gate.py`](../../src/cite_and_seek/agent/gate.py#L82-L96)). It refuses to render if a cited range no longer matches its ledger hash ([`gate.py`](../../src/cite_and_seek/agent/gate.py#L65-L79)). The reviewer answers approve, refuse or defer, and the gate writes a numbered record with approver, UTC time, decision and the **SHA-256 of the exact bytes displayed** ([`gate.py`](../../src/cite_and_seek/agent/gate.py#L103-L117)).
- **Post rechecks the binding.** `agent post` reads only the latest record, renders the display again, and refuses unless the decision is `approve` and the new SHA-256 equals the recorded one. It refuses every `eval` answer, even an approved one ([`gate.py`](../../src/cite_and_seek/agent/gate.py#L120-L147)).
- **Tests:** [`tests/test_agent_gate.py`](../../tests/test_agent_gate.py) (display content, byte stability, hash per decision, post refusals) and fixture 6 ([`tests/test_agent_adversarial.py`](../../tests/test_agent_adversarial.py#L85-L102)).

**Demonstrated** on 2026-12-20 at commit `5007210`, with the frozen agent on synthetic incidents ([`evidence/gate-demonstration.md`](evidence/gate-demonstration.md)):

| Case | Incident | Outcome |
|---|---|---|
| Approve | SCN-01 | SIMULATED POST written ([evidence](evidence/gate-demonstration.md#1-scn-01-approve-then-post)) |
| Defer | SCN-04 | Post refused: latest decision is `defer` ([evidence](evidence/gate-demonstration.md#2-scn-04-defer-then-post)) |
| Refuse | SCN-03 | Post refused: latest decision is `refuse`; the owner judged one claim unsupported ([evidence](evidence/gate-demonstration.md#3-scn-03-refuse-then-post)) |
| Tamper | SCN-05 | Approved, then one character of the saved answer changed; post refused on SHA-256 mismatch ([evidence](evidence/gate-demonstration.md#4-scn-05-approve-change-one-character-then-post)) |

**Limit:** the hash proves what was shown, not that it was read carefully ([`06-premortem.md`](06-premortem.md#2-failures-my-design-does-not-catch)).

## Pre-run gates

| Gate | What it enforced | Where | Status |
|---|---|---|---|
| **Integrity check** | `git diff --quiet v0.0 -- evaluation/questions evaluation/synthetic_incidents && echo PASS \|\| echo FAIL` must print `PASS`; the owner runs it, not the agent | Decision 1 ([`docs/decisions.md`](../decisions.md#1-eval-files-locked-golden-set-unreadable-to-claude)), commit `7fb962e` | Human observation (owner's report, 2026-12-20): the owner ran it in their own terminal before every commit on this branch, and it printed `PASS` each time ([`07-evidence.md`](07-evidence.md#commands-and-results), row 16). |
| **Clean-tree guard** | Every evaluation run refuses to start with uncommitted changes outside `results/`, so each result traces to a commit | [`eval/runinfo.py`](../../src/cite_and_seek/eval/runinfo.py#L34-L49), called first in [`eval/agent_run.py`](../../src/cite_and_seek/eval/agent_run.py#L176-L177) | Tested: [`tests/test_eval_agent_run.py`](../../tests/test_eval_agent_run.py#L218-L227) |
| **Leakage check** | No golden question and no incident expected answer appears verbatim in `corpus/`; prints counts and IDs only; refuses to run inside Claude Code | [`scripts/check_leakage.py`](../../scripts/check_leakage.py#L41-L60), decision 1 amendment (commit `5e0fad6`) | Refusal inside Claude Code tested ([`tests/test_check_leakage.py`](../../tests/test_check_leakage.py#L38)). Human observation (owner's report, 2026-12-20): the owner ran it on 2026-12-18 before the first agent tuning run and again before the held-out agent run, as decision 27 requires. Both times it printed 37 corpus files searched, 53 golden questions and 10 incident expected answers checked, `matches: 0`, `PASS` ([`07-evidence.md`](07-evidence.md#commands-and-results), rows 17 and 18). |
| **Preregistration** | Hypothesis, primary metric, guards and verdict tiers fixed before any tuning-split or held-out output was seen; the verdict tiers were amended in `c50ddd1` after dev-set smoke-test outputs | Decision 26 ([`docs/decisions.md`](../decisions.md#26-v20-preregistration-agent-vs-frozen-rag-v10)), commit `ec0a2ea`; amendment `c50ddd1` | Ancestry checked ([`07-evidence.md`](07-evidence.md#commit-order)) |
| **Freeze** | Instructions, settings, limits, retrieval and judge fixed before any agent run was judged and before the held-out run; at most 2 instruction revisions on tuning | Decision 27 ([`docs/decisions.md`](../decisions.md#27-frozen-v20-agent-configuration)), commit `1c7b510` | `git diff --stat 1c7b510 77c024a -- src/cite_and_seek/agent` was empty ([`README.md`](../../README.md#verify-our-claims)) |
| **Once-only held-out check** | `eval run --system agent --final` refuses if any held-out agent run exists, finished (a results file) or started (a marker written before the first question) | [`eval/agent_run.py`](../../src/cite_and_seek/eval/agent_run.py#L56-L72), [`eval/agent_run.py`](../../src/cite_and_seek/eval/agent_run.py#L176-L197); decision 27 amendment (commit `60f5e4c`, implemented in `d99cc49`) | Tested: [`tests/test_eval_agent_run.py`](../../tests/test_eval_agent_run.py#L228-L266). The held-out agent run happened once, results committed in `77c024a` |

Also before any API call: the $25 run limit ([`budget.py`](../../src/cite_and_seek/agent/budget.py#L34-L40), tested in [`tests/test_eval_agent_run.py`](../../tests/test_eval_agent_run.py#L203-L217)).

## Project permission rules for Claude Code

[`.claude/settings.json`](../../.claude/settings.json) denied Claude Code these actions (decision 1 and L4, L5, L6, L14 in [`docs/decisions.md`](../decisions.md#leakage-controls)):

| Rule | Effect |
|---|---|
| `Read(/evaluation/questions/golden_set.json)` | Golden questions and answers kept out of Claude Code's context |
| `Read(/evaluation/synthetic_incidents/**)` | Incident originals with expected answers kept out |
| `Read(/evaluation/README.md)`, `Edit(/evaluation/README.md)` | README counts left for the owner (decision 10) |
| `Edit(/evaluation/questions/**)`, `Edit(/evaluation/synthetic_incidents/**)`, `Edit(/evaluation/splits/**)` | Frozen evaluation files cannot be edited |
| `Read(/reports/**)` | Per-question answers, judge reasons, traces, approvals and posts kept out (L14) |
| `Read(/.env)`, `Read(/.env.*)` | API keys kept out |
| `Bash(git show …)`, `Bash(git cat-file …)`, `Bash(git grep …)`, including `git -C … ` forms | Golden content kept out through git history (L6) |

What the rules blocked, as recorded:

- Claude Code's attempts to run the integrity check were denied, most likely because the Read deny rules cover `git diff` on locked paths; decision 1 was amended so the owner runs it ([`docs/decisions.md`](../decisions.md#1-eval-files-locked-golden-set-unreadable-to-claude), Amended).
- For the gate demonstration, Claude Code could not read the saved answers or approval records under `reports/`, so the owner made the tamper edit and the post outcomes were recorded from the owner's terminal ([`evidence/gate-demonstration.md`](evidence/gate-demonstration.md#code-inspection), Not inspected).
- The absence of a saved answer for a fault-injection run was checked by the owner, because Claude Code cannot read `reports/` ([`evidence/controlled-failure.md`](evidence/controlled-failure.md#model-output-fault-injection-grep-only)).

**Limit:** these rules govern Claude Code's tools. They do not stop a script Claude Code writes from reading a locked file, which is why the leakage check refuses to run inside a Claude Code session and the integrity check is owner-run.
