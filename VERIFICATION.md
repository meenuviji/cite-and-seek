# Verification

How the v2.0 result and the repository were checked, in the course template's fields. My overall sign-off is in [`docs/packet/sign-off.md`](docs/packet/sign-off.md); every command and observed result, with its date and label, is in [`docs/packet/07-evidence.md`](docs/packet/07-evidence.md).

**Candidate version or content identifier:** The held-out agent run `20261219T002209Z-agent-ab1b8f3` ran at commit `ab1b8f3`, with the agent configuration frozen at `1c7b510` (decision 27); its results were committed in `77c024a`. `git diff --stat 1c7b510 77c024a -- src/cite_and_seek/agent` was empty ([`07-evidence.md`](docs/packet/07-evidence.md#commands-and-results), row 12). The fresh-clone checks ran at `a970d1b` and `72bce60`.

**Input sources, fixtures or simulations:**
- The golden question set and the 10 synthetic incidents, frozen at tag `v0.0` (decision 1), split into a tuning split (42 questions) and a held-out split (9 answerable, 2 unanswerable) by decision 17.
- The corpus under `corpus/`, 37 files ([`07-evidence.md`](docs/packet/07-evidence.md#commands-and-results), rows 17 and 18).
- 6 adversarial fixtures, with a scripted fake model, a test-only corpus and no network ([`tests/test_agent_adversarial.py`](tests/test_agent_adversarial.py); [contract section 13](docs/agent-contract.md#13-leakage-check-and-adversarial-fixtures)).
- A fault injection on dev query 1 (`--fault grep-only`), and the stripped incidents SCN-01 to SCN-05 for the gate demonstration.

**Environment and exact commands:** My Mac (Apple M5, 16 GB; [`docs/RESULTS-v2.0.md`](docs/RESULTS-v2.0.md#6-cost-and-latency-held-out-2), section 6), Python 3.12 through uv (CPython 3.12.15 in the fresh clone). Generator `gpt-5.4-mini-2026-03-17`, judge `gemini-3.6-flash` (decision 27). Commands, as recorded in [`07-evidence.md`](docs/packet/07-evidence.md#commands-and-results):
- `uv run pytest -q`
- Fresh clone, with `HF_HOME` set to a new, empty folder: `rm -rf /tmp/cs-fresh /tmp/cs-fresh-hf && git clone https://github.com/meenuviji/cite-and-seek.git /tmp/cs-fresh && cd /tmp/cs-fresh && export HF_HOME=/tmp/cs-fresh-hf && uv sync && uv run python scripts/fetch_model.py && uv run pytest -q` ([`fresh-clone.md`](docs/packet/evidence/fresh-clone.md#second-attempt-passed))
- Integrity check, before every commit: `git diff --quiet v0.0 -- evaluation/questions evaluation/synthetic_incidents && echo PASS || echo FAIL`
- Leakage check, before the first tuning run and before the held-out run: `uv run python scripts/check_leakage.py`
- `uv run pytest -v tests/test_agent_adversarial.py`
- `uv run cite-and-seek agent ask --dev 1 --fault grep-only`
- `uv run cite-and-seek agent ask --incident SCN-01` to `SCN-05`, then `uv run cite-and-seek agent gate review <answer_id>` and `uv run cite-and-seek agent post <answer_id>`
- Held-out agent run, `eval run --system agent --final`, once ([`07-evidence.md`](docs/packet/07-evidence.md#commands-and-results), row 13)

**Acceptance criteria fixed before checking:**
- Integrity: the check prints `PASS` ([decision 1](docs/decisions.md#1-eval-files-locked-golden-set-unreadable-to-claude)).
- Leakage: 0 matches; the script exits 1 on any match ([decision 1](docs/decisions.md#1-eval-files-locked-golden-set-unreadable-to-claude), 2026-12-18 amendment, recorded before the first tuning-split agent run).
- Verdict: supported only if the agent's judged-correct gain over RAG on the 9 held-out answerable questions is at least 3, judged incorrect stays at or below 3/9, and correct abstentions stay at or above 1/2 ([decision 26](docs/decisions.md#26-v20-preregistration-agent-vs-frozen-rag-v10), preregistered before any tuning-split run).
- One frozen configuration, run once on the held-out split, with nothing changed afterwards ([decision 25](docs/decisions.md#25-frozen-v10-configuration) for RAG, [decision 27](docs/decisions.md#27-frozen-v20-agent-configuration) for the agent).
- An answer is accepted only if every citation points at lines the agent read ([contract section 8](docs/agent-contract.md#8-stop-condition-validatorpy-looppy)); each adversarial fixture must be caught by its named control ([contract section 13](docs/agent-contract.md#13-leakage-check-and-adversarial-fixtures)).
- Owner check of the three held-out recoveries: the gain under my labels is read against decision 26's tiers ([decision 28](docs/decisions.md#28-post-hoc-owner-check-of-the-held-out-agent-recoveries), committed in `998f66b` before I entered the labels in `c498101`).
- Fresh clone: a passing test suite from `git clone` with only the documented commands ([`fresh-clone.md`](docs/packet/evidence/fresh-clone.md)). No decision fixed this criterion in advance.

**Expected result:** Each check's expected result is its acceptance criterion above. My numeric expectations for the held-out comparison, written in the premortem before any agent code, are in [`PREDICTIONS.md`](PREDICTIONS.md).

**Observed result:**
- Integrity check `PASS` before every commit, and leakage check `matches: 0`, `PASS` both times, over 37 corpus files, 53 golden questions and 10 incident expected answers. Both were run by me, and their output was not saved to a file ([`07-evidence.md`](docs/packet/07-evidence.md#commands-and-results), rows 16 to 18).
- Held-out run: 11 questions, 0 halted. Agent 8/9 judged correct against RAG 5/9, a gain of +3; judged incorrect 0/9; correct abstentions 2/2. Verdict supported ([`docs/RESULTS-v2.0.md`](docs/RESULTS-v2.0.md#2-headline-verdict-supported); `results/20261219T004121Z-compareagent-77c024a.json`).
- Decision 28: I labelled all three recoveries (Q005, Q006, Q028) correct, after the fact and not blind; the gain stays +3 under my labels ([`results/v2.0-heldout-owner-check.md`](results/v2.0-heldout-owner-check.md)).
- All 6 adversarial fixtures passed ([`07-evidence.md`](docs/packet/07-evidence.md#commands-and-results), row 3).
- Fresh clone: 477 passed at `a970d1b` and 497 passed at `72bce60`, from an empty model cache with no `.env` ([`fresh-clone.md`](docs/packet/evidence/fresh-clone.md)).

**Checks that failed and subsequent revision:**
- 2026-12-20, first fresh-clone test. It failed with `can't open file .../scripts/fetch_model.py`, because the script had not been pushed. I pushed `a970d1b` and reran from an empty cache, and 477 passed. A second fresh clone at `72bce60` passed 497 ([`fresh-clone.md`](docs/packet/evidence/fresh-clone.md)).
- 2026-12-18, agent tuning run, revision 0. 3 questions halted with `validation_failed_twice` (Q011, Q027, Q031), and 31 of 42 ended after a single search. Validator verdict codes were not yet recorded for this run. I started recording verdict codes per question (`02e720a`), then wrote revision 1 (`01402fc`) ([decision 26 revision log](docs/decisions.md#26-v20-preregistration-agent-vs-frozen-rag-v10); `results/20261218T223927Z-agent-84bea33.json`).
- 2026-12-18, agent tuning run, revision 1. 10 questions halted, and all 25 `format` failures were mismatches between the citations in the answer text and the citations list. I fixed the citation instruction instead of loosening the validator, in revision 2 (`f0ccee1`), which had 0 halts ([decision 26 revision log](docs/decisions.md#26-v20-preregistration-agent-vs-frozen-rag-v10); `results/20261218T232107Z-agent-01402fc.json`).
- 2026-12-18, controlled failure, live `--fault grep-only`. It did not trigger: the model abstained instead of citing a line it had only seen. I kept it separate from the fixture run, which triggered the failure and was caught by the validator ([`controlled-failure.md`](docs/packet/evidence/controlled-failure.md#model-output-fault-injection-grep-only)).
- 2026-12-18, validator on a live run (revision 1, Q015). It triggered: the first proposal cited unread lines, the validator returned `not_read`, and the model corrected it on the retry. I recorded it as the first live observation of the predicted failure (`22b0d3e`) ([`controlled-failure.md`](docs/packet/evidence/controlled-failure.md#model-output-tuning-run-revision-1)).
- 2026-12-20, external review, finding 1. The decision 26 verdict rested on unchecked judge labels for exactly the three agent-only recoveries (Q005, Q006, Q028). I committed decision 28 before grading (`998f66b`), then graded the three. All were correct, though not blind, and the gain stays +3 under my labels (`c498101`) ([`09-audit-note.md`](docs/packet/09-audit-note.md#reviewers-findings-and-my-judgments); [decision 28](docs/decisions.md#28-post-hoc-owner-check-of-the-held-out-agent-recoveries); [`results/v2.0-heldout-owner-check.md`](results/v2.0-heldout-owner-check.md)).

**Shared assumptions or common errors:**
- The judge's labels decide the verdict, and the judge was calibrated only on tuning-split RAG answers (15/15) and checked on 17 agent tuning answers ([decision 25](docs/decisions.md#25-frozen-v10-configuration) limitations; [`docs/RESULTS-v2.0.md`](docs/RESULTS-v2.0.md#9-limits)). I am the only grader, and for some borderline cases I used ChatGPT as a second check ([`sign-off.md`](docs/packet/sign-off.md#owner-grading-and-judge-calibration)).
- A valid citation shows the agent read the cited lines, not that they support the claim. SCN-03 passed the validator and was stopped only at the human gate ([`09-audit-note.md`](docs/packet/09-audit-note.md#reviewers-findings-and-my-judgments), finding 1b).
- A clone contains only what is on GitHub, not my working tree. That is why the first fresh-clone test failed ([`fresh-clone.md`](docs/packet/evidence/fresh-clone.md#first-attempt-failed)).
- The leakage check finds verbatim copies only, not paraphrases ([decision 1](docs/decisions.md#1-eval-files-locked-golden-set-unreadable-to-claude)).

**Remaining limits:** Listed under "Not checked" in [`sign-off.md`](docs/packet/sign-off.md#not-checked).
- The other five correct held-out agent answers (Q014, Q025, Q026, Q030, Q045) carry only the judge's label.
- The agent's run-to-run variance on held-out is unmeasured, because it ran once.
- The golden answers were verified by reading the code, never by running the API.
- No multi-query RAG baseline was run.
- Nothing was tested on platforms other than my Mac.
- The integrity and leakage checks have no saved output, and commit order cannot prove when outputs were seen ([`09-audit-note.md`](docs/packet/09-audit-note.md#gap-account)).

**Reviewer or automated checker:**
- I (Meena Periasamy) ran, in my own terminal, the integrity and leakage checks, both fresh clones, all owner grading, the gate demonstration and the decision 28 check.
- Claude Code ran `uv run pytest` on my machine and did the code inspections ([`07-evidence.md`](docs/packet/07-evidence.md#commands-and-results), rows 1, 1a, 3, 11 and 12).
- Automated checkers: the validator and the policy ([agent contract](docs/agent-contract.md)), the test suite, and the judge `gemini-3.6-flash`.
- External reviewer: a new Claude chat with no project or memory, on 2026-12-20 ([`09-audit-note.md`](docs/packet/09-audit-note.md#reviewer-and-method)).

**Handoff and owner:** Owner: Meena Periasamy. The claim I sign and the claims I withhold are in [`sign-off.md`](docs/packet/sign-off.md#signed-or-withheld). A reader can recheck the commit order and the frozen agent code with the commands in [README "Verify our claims"](README.md#verify-our-claims).
