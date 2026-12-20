# 02. Data boundary

Labels: **public** (published by someone, under a stated licence or terms), **synthetic** (written for this project, describing invented situations), **internal** (produced by this project and kept on the owner's machine), **personal** (identifies a person), **unknown** (not established).

## Sources and files

| Source or file | Label | What it is | Evidence |
|---|---|---|---|
| `corpus/code/`, `corpus/tests/`, `corpus/migrations/` | public | Upstream source of [Franklindot04/ecommerce-api](https://github.com/Franklindot04/ecommerce-api), byte-identical to upstream commit `aa86f56` | [`docs/decisions.md`](../decisions.md#6-baseline-chunking), Verification |
| `corpus/docs/LICENSE` | public | Upstream MIT licence, "Copyright (c) 2025 Ajero Franklin" | [`corpus/docs/LICENSE`](../../corpus/docs/LICENSE), [`SOURCES.md`](../../SOURCES.md#third-party-software-and-data) |
| `corpus/docs/architecture.md` | public | Derived from the upstream README (131 of 142 non-blank lines verbatim) | [`docs/decisions.md`](../decisions.md#6-baseline-chunking) |
| `corpus/docs/requirements.txt` | public | Upstream dependency list; part of the corpus, not this project | [`docs/decisions.md`](../decisions.md#8-environment) |
| `corpus/incidents/SCN-01.md` … `SCN-10.md` | synthetic | Stripped copies of the incident scenarios: `scenario`, `hypothetical_situation`, `label` only | [`docs/decisions.md`](../decisions.md#2-stripped-incident-copies-for-the-corpus) |
| `evaluation/synthetic_incidents/` | synthetic | Incident originals with expected answers; written by the owner, commit `8cb8348` | [`SOURCES.md`](../../SOURCES.md#what-i-wrote) |
| `evaluation/questions/golden_set.json` | public | 53 golden questions and answers written and verified by the owner, committed to this public repository (decision 14 treats the set as public) | [`docs/decisions.md`](../decisions.md#14-llm-judge), [`SOURCES.md`](../../SOURCES.md#what-i-wrote) |
| `evaluation/splits/golden_split.json` | public | Question IDs only, tuning and held-out | [`docs/decisions.md`](../decisions.md#17-golden-split-and-reporting) |
| `dev/dev_queries.txt` | synthetic | Developer-written smoke-test queries, never golden questions | [`docs/decisions.md`](../decisions.md#7-smoke-testing) |
| `tests/` fixture corpus | synthetic | Test-only files built in a temporary directory, including the planted-instruction file | [`tests/agent_fakes.py`](../../tests/agent_fakes.py) |
| `results/*.json`, `results/*.md` | internal, committed | Aggregate metrics, IDs and run configuration only (L15); no question text, answers or judge reasons | [`docs/decisions.md`](../decisions.md#leakage-controls) |
| `reports/` | internal | Per-question detail: golden questions, answers, judge reasons, agent traces, saved answers, approval records, simulated posts. Gitignored | [`.gitignore`](../../.gitignore), [`docs/agent-contract.md`](../agent-contract.md#10-trace) |
| `dev/traces/` | internal | Traces of dev-set and incident `agent ask` runs. Gitignored | [`.gitignore`](../../.gitignore) |
| `.env` | internal, secret | API keys (`OPENAI_API_KEY`, `GEMINI_API_KEY`, historically `ANTHROPIC_API_KEY`). Gitignored | [`.gitignore`](../../.gitignore), [`README.md`](../../README.md#optional-run-the-agent-needs-your-own-openai-api-key) |
| Owner's name, Meena Periasamy | personal | In `README.md`, `SOURCES.md` and git author metadata | [`SOURCES.md`](../../SOURCES.md#what-i-wrote) |
| Owner's email address | personal | In git author metadata of every commit; not written in any document | `git log --format='%ae' -1` |
| Owner's OS user name | personal | In approval records (`approver`, defaulting to the OS user name) and in absolute paths in committed evidence files | [`agent/cli.py`](../../src/cite_and_seek/agent/cli.py#L165), [`evidence/gate-demonstration.md`](evidence/gate-demonstration.md#1-scn-01-approve-then-post) |
| Stranger tester's name | personal | Named in `STRANGER-RUN.md` with his permission: he wrote "You can use my name" in his message to the owner of 2026-12-20 (human observation; the message is not in the repository) | [`STRANGER-RUN.md`](../../STRANGER-RUN.md) |
| `sentence-transformers/all-MiniLM-L6-v2`, revision `1110a243…` | public | Apache-2.0 embedding model, downloaded once to the local Hugging Face cache, then loaded offline | [`SOURCES.md`](../../SOURCES.md#third-party-software-and-data), [`evidence/fresh-clone.md`](evidence/fresh-clone.md) |
| Python dependencies in `uv.lock` | public | Licences listed per package | [`SOURCES.md`](../../SOURCES.md#third-party-software-and-data) |
| Training data of the hosted models | unknown | Whether the generator or judge saw this public repository or the golden set in training is not known; the closed-book baseline is the guard | [`docs/decisions.md`](../decisions.md#14-llm-judge), Known tradeoff |

**Corpus licence:** MIT, confirmed from [`corpus/docs/LICENSE`](../../corpus/docs/LICENSE).

## What leaves the machine

| Destination | What was sent | Retention |
|---|---|---|
| OpenAI Responses API, `gpt-5.4-mini-2026-03-17` (generator and agent) | Agent instructions, the question (golden, dev or incident), and every chunk or line range the agent retrieved. Every request sets `store` to false ([`agent/loop.py`](../../src/cite_and_seek/agent/loop.py#L163-L165), [`generation.py`](../../src/cite_and_seek/generation.py#L410)). | **Provider policy, not verified by me.** |
| Google Gemini API, `gemini-3.6-flash` (judge) | The golden question, `ground_truth_answer`, `expected_facts`, and the candidate answer. Free tier until 2026-12-16, then a Tier 1 paid account ([`docs/decisions.md`](../decisions.md#14-llm-judge)). | **Provider policy, not verified by me.** Decision 14 judged free-tier data use acceptable because the golden set is already public. |
| Anthropic API, `claude-haiku-4-5-20251001` (historical generator, v0.1 and the first v0.2 run) | Questions and retrieved chunks ([`docs/decisions.md`](../decisions.md#9-generation-llm)). | **Provider policy, not verified by me.** |
| Anthropic, through Claude Code (the coding agent used to build the project) | Files Claude Code read in this repository. The project settings deny it the golden set, the incident originals, `evaluation/README.md`, `.env` and `reports/` ([`.claude/settings.json`](../../.claude/settings.json)). | **Provider policy, not verified by me.** |
| ChatGPT (OpenAI), used by the owner, not by the system | Some borderline grading cases, as a second check before the owner decided. It never saw the judge's labels ([`SOURCES.md`](../../SOURCES.md#what-claude-contributed)). Which cases, and what text, was not recorded. | **Provider policy, not verified by me.** |
| Hugging Face Hub | A download request for the embedding model, once, from `scripts/fetch_model.py`. Nothing from the project is uploaded. | Not applicable. |
| GitHub | Everything committed, including the golden set and `results/`. `reports/`, `dev/traces/` and `.env` are gitignored, so they are never pushed. | Public repository. |

## Controls on secrets and per-question data

- **`.env` is gitignored** ([`.gitignore`](../../.gitignore)) and Read-denied to Claude Code ([`.claude/settings.json`](../../.claude/settings.json)). Code loads it at runtime with python-dotenv and never prints the key ([`agent/cli.py`](../../src/cite_and_seek/agent/cli.py#L37-L40), [`docs/decisions.md`](../decisions.md#9-generation-llm), Secrets).
- **The agent cannot reach `.env`, `evaluation/` or `reports/`**: every path is canonicalized and must stay under `corpus/` ([`agent/policy.py`](../../src/cite_and_seek/agent/policy.py#L18-L28)); tested through `../`, absolute paths and symlinks ([`tests/test_agent_policy.py`](../../tests/test_agent_policy.py#L34-L65)).
- **`reports/` is unreadable to Claude Code by project settings:** `Read(/reports/**)` is denied in [`.claude/settings.json`](../../.claude/settings.json) (L14, [`docs/decisions.md`](../decisions.md#leakage-controls)). Facts about files there in this packet come from the owner's terminal, labelled as human observation ([`evidence/gate-demonstration.md`](evidence/gate-demonstration.md#code-inspection), Not inspected).
- **Free-text `agent ask --question` traces go to `reports/agent/traces/`**, so typed golden text never reaches a folder Claude Code can read; dev and incident traces go to `dev/traces/` ([`agent/cli.py`](../../src/cite_and_seek/agent/cli.py#L75-L87)).

## Retention and deletion of local runs, traces and reports

**Policy (owner, 2026-12-20):** Local runs, traces and reports in reports/ and dev/ are kept on my machine until final course grades are posted, then deleted. Committed results/ files are aggregates and IDs only and stay in the public repository.

As of 2026-12-20, by code inspection:

- **Nothing is deleted automatically.** No code in the repository removes runs, traces, answers, approvals or posts, so the deletion above is a manual step by the owner.
- **Where they are:**
  - Evaluation answers and traces: `reports/runs/<run_id>/` ([`eval/runinfo.py`](../../src/cite_and_seek/eval/runinfo.py#L18)).
  - Saved demo answers, approval records, simulated posts: `reports/agent/answers/`, `reports/agent/approvals/`, `reports/posted/` ([`agent/cli.py`](../../src/cite_and_seek/agent/cli.py#L27-L31)).
  - Dev and incident traces: `dev/traces/<answer_id>/trace.jsonl`.
- **What deletion would remove:** deleting `reports/` removes every per-question record behind `results/`, so the committed aggregates could no longer be traced to individual answers. It would also remove the held-out marker files that the once-only check reads; the committed held-out results file would still block a second held-out agent run ([`eval/agent_run.py`](../../src/cite_and_seek/eval/agent_run.py#L61-L72)).
- **Deletion command, after grades are posted:** `rm -rf reports/ dev/traces/`. Not yet run. `dev/dev_queries.txt` is committed, so only the gitignored `dev/traces/` is local data.
- **Not verified:** whether these folders are included in the owner's machine backups, and what the providers keep (above).
