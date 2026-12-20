# Cite & Seek

Cite & Seek is an agent that answers questions about a real codebase ([Franklindot04/ecommerce-api](https://github.com/Franklindot04/ecommerce-api), MIT) with line-level citations; on the held-out questions it answered more correctly than a frozen one-shot RAG baseline on the same model and judge (8 of 9 vs 5 of 9), but this sample is too small to show that the agent is better in general, because the paired 95% interval for the gain includes zero. By the rule preregistered in decision 26, the verdict is supported: the gain met the threshold and both guards passed. The sample is small: the paired 95% interval for the gain is [−0.07, 0.63], and on the tuning split the agent correctly refused only 4 of 6 unanswerable questions, so the same abstention guard would have failed there.

## Purpose

Cite & Seek is an agent that answers questions about a real codebase ([Franklindot04/ecommerce-api](https://github.com/Franklindot04/ecommerce-api), MIT) with line-level citations. The final project is an agent that searches the codebase with tools, compared against that RAG system after it was frozen as v1.0.

## Course submission

INFO 7375 Final Project, Meena Periasamy.

Course packet ([`docs/packet/`](docs/packet/)): [01 brief](docs/packet/01-brief.md), [02 data boundary](docs/packet/02-data-boundary.md), [03 action surface map](docs/packet/03-action-surface-map.md), [04 plan](docs/packet/04-plan.md), [05 gates](docs/packet/05-gates.md), [06 premortem](docs/packet/06-premortem.md), [07 evidence](docs/packet/07-evidence.md), [08 artifact](docs/packet/08-artifact.md), [09 audit note](docs/packet/09-audit-note.md), [10 transfer reflection](docs/packet/10-transfer-reflection.md), [sign-off](docs/packet/sign-off.md), [driver seat](docs/packet/driver-seat.md). Also [`FRICTIONAL.md`](FRICTIONAL.md) and [`SOURCES.md`](SOURCES.md).

The October pitch was a document question-answering tool. It became a retrieval-augmented generation (RAG) system first, evaluated on a golden question set written and frozen before any retrieval code existed. The final project is an agent that searches the codebase with tools, compared against that RAG system after it was frozen as v1.0.

## How it works

### The agent (v2.0)

The agent is a loop around one model, `gpt-5.4-mini-2026-03-17` at temperature 0 (decision 21). On each turn the model must call exactly one tool. The full specification is [`docs/agent-contract.md`](docs/agent-contract.md), and the frozen configuration is decision 27 in [`docs/decisions.md`](docs/decisions.md).

- **Loop** ([`agent/loop.py`](src/cite_and_seek/agent/loop.py)): sends the conversation, runs the tool the model chose, appends the result, and writes every step to a `trace.jsonl` file.
- **Tools** ([`agent/tools.py`](src/cite_and_seek/agent/tools.py)):
  - `semantic_search(query)`: the RAG v1.0 retriever, top 5 chunks.
  - `grep(pattern)`: case-insensitive literal search, at most 20 hits.
  - `read_file(path, start, end)`: numbered lines, at most 200 per call.
  - `propose_answer(answer, citations)` and `abstain(reason)`: end the turn.

  There is no write tool.
- **Permission policy** ([`agent/policy.py`](src/cite_and_seek/agent/policy.py)): checked before every call. Only the five tools are allowed. Every path is resolved, symlinks included, and must stay under `corpus/`, so `evaluation/`, `reports/`, and `.env` are unreachable. Three refusals halt the run.
- **Budget** ([`agent/budget.py`](src/cite_and_seek/agent/budget.py)): checked before every call. At most 8 counted tool calls, then one final turn restricted to `propose_answer` or `abstain`. Also $0.50 and 120 seconds per question, and a $25 limit per evaluation run, checked before it starts.
- **Evidence ledger** ([`agent/ledger.py`](src/cite_and_seek/agent/ledger.py)): records every chunk and line range the agent was shown, with a SHA-256 of the content. Lines returned by `semantic_search` or `read_file` count as read. A `grep` hit counts only as seen.
- **Stop condition** ([`agent/validator.py`](src/cite_and_seek/agent/validator.py)): a run never ends because the model says it is done. Every `propose_answer` is validated: every citation must lie within lines the ledger records as read, and the citations in the answer text must match the citation list exactly. A failure gets one retry with feedback. A second failure halts the run.
- **Terminal states:** every run ends in exactly one of three states:
  - a validated answer;
  - an abstention, via `abstain()`;
  - halted, with a recorded reason: `budget`, `wallclock`, `policy_refusals`, `validation_failed_twice`, `no_tool_call`, or `api_error`.

  Only `abstain()` counts as an abstention.
- **Human gate** ([`agent/gate.py`](src/cite_and_seek/agent/gate.py)): `agent gate review` shows the answer with the cited lines read fresh from the corpus files, not the model's text. It refuses if a cited file no longer matches the ledger hash. The reviewer approves, refuses, or defers, and the gate records the SHA-256 of the exact bytes shown. `agent post` rebuilds the display, refuses unless the latest decision is `approve` and the hash still matches, and writes only a file labelled **SIMULATED POST**. Evaluation answers can never be posted. Demonstrated in [`docs/packet/evidence/gate-demonstration.md`](docs/packet/evidence/gate-demonstration.md).

### The baseline (RAG v1.0)

One-shot RAG, frozen in decision 25:
1. The corpus is split into chunks of about 200 tokens that follow line boundaries ([`corpus.py`](src/cite_and_seek/corpus.py)).
2. Each chunk is embedded with `all-MiniLM-L6-v2` ([`embedding.py`](src/cite_and_seek/embedding.py)), and the top 5 are found by exact cosine search ([`retrieval.py`](src/cite_and_seek/retrieval.py)).
3. The same model answers from those 5 chunks only, citing `[path:start-end]` or replying `ABSTAIN:` ([`generation.py`](src/cite_and_seek/generation.py)).

Both arms are graded by the same judge, `gemini-3.6-flash`, which is from a different model family than the generator (decision 14).

## How to run

Verified on macOS on Apple silicon, from a fresh clone with an empty model cache and no `.env`, on 2026-12-20: 477 passed at `a970d1b`, and again 497 passed at `72bce60` ([`docs/packet/evidence/fresh-clone.md`](docs/packet/evidence/fresh-clone.md#second-fresh-clone-test-2026-12-20)). Linux has not been tested.

### Prerequisites

- **git.**
- **uv**, installed with its official installer:

  ```bash
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

  Open a new terminal afterwards so `uv` is on your `PATH`. Do not install Python separately: `uv` installs Python 3.12 itself.

### Install and test (no API key needed)

```bash
git clone https://github.com/meenuviji/cite-and-seek.git
cd cite-and-seek
uv sync
uv run python scripts/fetch_model.py
uv run pytest -q
```

- **`uv sync`** installs Python 3.12 and the dependencies, including pytest.
- **`scripts/fetch_model.py`** downloads the ~90 MB embedding model once and checks that it is the exact version the evaluation used. The agent loads the model offline, so this step is required. Success ends with:

  ```
  sentence-transformers/all-MiniLM-L6-v2 revision 1110a243fdf4706b3f48f1d95db1a4f5529b4d41
  offline load: OK
  OK
  ```

  Progress bars and a Hugging Face warning about unauthenticated requests may appear first. Both are harmless.
- **`pytest -q`**: expect `501 passed`. No API key is needed; the tests use scripted fakes and a test-only corpus.

### Optional: run the agent (needs your own OpenAI API key)

Use your own key, never someone else's. Create a file named `.env` in the repository root containing one line:

```
OPENAI_API_KEY=your-key-here
```

`.env` is gitignored. Then run the agent on the first dev-set query, "What happens when a client exceeds the request limit?":

```bash
uv run cite-and-seek agent ask --dev 1
```

It prints an answer ID, the terminal state, the answer with its citations (or the abstention reason), the step count, and the cost. Recorded agent runs cost under one cent per question ($0.0029 to $0.0069 in the gate demonstration), with a hard limit of $0.50. The trace goes to `dev/traces/<answer_id>/trace.jsonl`. An answered run is also saved for the human gate:

```bash
uv run cite-and-seek agent gate review <answer_id>   # shows the answer and the real cited lines; asks approve/refuse/defer
uv run cite-and-seek agent post <answer_id>          # writes a SIMULATED POST only if approved and unchanged
```

Other keys are needed only to rerun parts of the evaluation:
- **`GEMINI_API_KEY`:** rerunning the judge (`eval judge`).
- **`ANTHROPIC_API_KEY`:** only the historical Haiku generator (`--generator haiku`).

## Troubleshooting

- **On macOS, `git --version` opens a dialog to install the Command Line Tools:** accept it, wait for the install to finish, then continue.
- **One test fails, `test_retriever_loads_with_no_network`, with `OSError: We couldn't connect to 'https://huggingface.co'`:** `scripts/fetch_model.py` was skipped. Run `uv run python scripts/fetch_model.py`, then the tests again.
- **`fetch_model.py` stops with `HF_HUB_OFFLINE is set` (or `TRANSFORMERS_OFFLINE`):** your shell has offline mode on. Run `unset HF_HUB_OFFLINE TRANSFORMERS_OFFLINE`, then the script again.
- **Anything else:** check that git and uv are installed and on your `PATH` (`git --version`, `uv --version`). After installing uv, open a new terminal.

## Results

Every rate is count/n with a 95% Wilson interval. One question is 11 points on the 9 held-out answerable questions.

### RAG v1.0 (frozen baseline): [`docs/RESULTS-v1.0.md`](docs/RESULTS-v1.0.md)

| Metric | Tuning (36 answerable, 6 unanswerable) | Held-out (9 answerable, 2 unanswerable) |
|---|---|---|
| Judged correct | 23/36 = 0.639 [0.48, 0.78] | 5/9 = 0.556 [0.27, 0.81] |
| False abstentions | 8/36 = 0.222 [0.12, 0.38] | 1/9 = 0.111 [0.02, 0.43] |
| Correct abstentions | 6/6 | 2/2 |
| Citation validity | 46/46 | 15/15 |
| hit@5 | 31/36 = 0.861 [0.71, 0.94] | 7/9 = 0.778 [0.45, 0.94] |

The v0.3 experiment, which relaxed the abstention criterion, was rejected by its preregistered rules (decision 24). Most of the abstentions it removed had been warranted.

### Agent v2.0 vs RAG v1.0: [`docs/RESULTS-v2.0.md`](docs/RESULTS-v2.0.md)

| Held-out | RAG v1.0 | Agent |
|---|---|---|
| Judged correct | 5/9 = 0.556 [0.27, 0.81] | **8/9 = 0.889 [0.57, 0.98]** |
| Judged incorrect (guard: at most 3/9) | 2/9 | 0/9 |
| Correct abstentions (guard: at least 1/2) | 2/2 | 2/2 |
| Halted | n/a | 0 |
| Cost per correct answer | $0.00222 | $0.00480 (2.2×) |

- **Verdict:** supported under decision 26: a gain of +3 (the threshold), both guards passed, and no question RAG got right was lost. Under owner labels for the three recoveries, the gain is also +3 (decision 28).
- **Guards:** The abstention guard (at least 1 of 2) fails only if both unanswerable questions are answered, so passing it is weak evidence. The agent's tuning abstentions (4/6) would have failed the decision 24 keep rule (5/6).
- **Paired difference:** +0.33, with a Newcombe interval of [−0.07, 0.63]. Nine questions cannot confirm the gain statistically.
- **Mechanism:** two of the three recoveries came from searching again after a retrieval miss, not from `read_file`, the mechanism the experiment was designed to test.
- **Tuning split** (optimistic, because the agent instructions were revised on it): judged correct 31/36 against RAG's 23/36. Correct abstentions fell to 4/6 against RAG's 6/6, below the guard's floor of 5/6.

## Verify our claims

The rules were committed before the results they govern. Each commit below is an ancestor of the next, which you can check from the commit graph, not from dates (dates can be edited; parent links cannot change without changing every later hash):

| Order | Commit | What |
|---|---|---|
| 1 | `29da311` | Premortem, written before any agent code ([`docs/packet/06-premortem.md`](docs/packet/06-premortem.md)) |
| 2 | `b3194e0` | Decision 25: frozen RAG v1.0 configuration |
| 3 | `28835fc` | RAG v1.0 held-out run, once |
| 4 | `84c18bb` | Agent contract, owner-approved |
| 5 | `cf1e581` | Agent contract tests, failing, written before the implementation |
| 6 | `ec0a2ea` | Decision 26: preregistered hypothesis, guards, and verdict tiers, before any tuning-split or held-out output was seen; dev-set smoke-test outputs preceded the decision 26 amendment (`c50ddd1`) |
| 7 | `32881b0`, `f2a4793`, `4c6cfa3` | Tuning runs, instruction revisions 0, 1, and 2 (not judged) |
| 8 | `1c7b510` | Decision 27: agent frozen, before any judge output on any agent run |
| 9 | `8421773` | Tuning-split judge results, after the freeze |
| 10 | `77c024a` | Agent held-out run, once |
| 11 | `34a3290` | Held-out verdict |

```bash
bash -c 'p=; for c in 29da311 b3194e0 28835fc 84c18bb cf1e581 ec0a2ea 32881b0 f2a4793 4c6cfa3 1c7b510 8421773 77c024a 34a3290; do [ -n "$p" ] && { git merge-base --is-ancestor $p $c && echo "$p -> $c ok" || echo "$p -> $c FAIL"; }; p=$c; done'
git diff --stat 1c7b510 77c024a -- src/cite_and_seek/agent   # empty: no agent code changed after the freeze
```

The RAG v1.0 held-out results were seen before the agent was designed (disclosed in decision 26). After the freeze, the only code change before the held-out run was the held-out gate in `src/cite_and_seek/eval/agent_run.py` (decision 27 amendment, `60f5e4c`).

## Repository contents

| Path | Contents |
|---|---|
| `src/cite_and_seek/` | RAG pipeline: `corpus.py`, `embedding.py`, `retrieval.py`, `generation.py`, `cli.py` |
| `src/cite_and_seek/agent/` | The agent: loop, tools, policy, budget, ledger, validator, gate |
| `src/cite_and_seek/eval/` | Evaluation harness: runs, judge, metrics, owner grading, reports |
| `tests/` | 501 tests on fakes and a test-only corpus; no network and no golden data |
| `corpus/` | What the system searches: upstream code, tests, migrations, docs, and incident reports with their answers removed |
| `evaluation/` | Golden question set, split, and incident originals, frozen at `v0.0` |
| `dev/dev_queries.txt` | Developer-written queries for smoke tests, never golden questions |
| `results/` | Committed aggregate results and run configurations |
| `docs/` | Decision log, agent contract, results write-ups, premortem, and evidence |
| `scripts/` | One-time setup (`fetch_model.py`) and maintenance scripts |

## Evaluation integrity

The golden set (53 questions: 45 answerable, 8 unanswerable) and 10 incident scenarios were written, verified against the code, and frozen at tag `v0.0`, before any retrieval code existed. The coding agent was denied read access to the golden set, the incident originals, and per-question reports. I ran a `git diff --quiet v0.0` integrity check before every commit. A fixed-seed split held out 11 questions, each of which ran once per arm. Every experiment was preregistered in [`docs/decisions.md`](docs/decisions.md) before it ran, and the leakage controls are listed there as L1 to L15.

## Known limitations

- **Small held-out split:** 9 answerable and 2 unanswerable questions. The verdict is the outcome of a rule fixed in advance, not a significance claim.
- **Abstention erosion:** on tuning, correct abstentions fell from 6/6 to 4/6 across the agent's instruction revisions. On held-out, both unanswerable questions were refused correctly, but two questions cannot show whether the erosion persists.
- **Mechanism differed from the prediction:** on the held-out set, the agent's gain came mostly from repeated search, not from `read_file`. Q005 and Q006, both RAG retrieval misses, were recovered by a second `semantic_search` call. Only Q028 used `read_file`. On the tuning set, `read_file` did support sub-claim (a), chunk-boundary recovery, for Q009, Q033, and Q034, but that tuning support is not independent evidence, because the revision-1 instructions were written in response to those questions' behaviour; held-out Q028 is the only independent instance. This is an observation, not a preregistered claim.
- **No faithfulness check:** the ledger proves that the agent read the lines it cites, not that they support the claim (decision 18). The human gate is where that is checked.
- **Partial judge calibration:** the judge agreed with my labels on 15/15 RAG answers and on 16/17 agent tuning answers. The three agent-only held-out recoveries (Q005, Q006, Q028) were owner-checked after the fact and labelled correct (decision 28; not blind, since the judge's labels were known; results/v2.0-heldout-owner-check.md). The other five correct held-out answers have no owner check.
- **Leakage check is verbatim only:** it matches golden text verbatim, so a paraphrased leak would pass it.
- **One grader, one codebase.** The golden set is public, so future models may have seen it.
- **Hosted generation is not bit-reproducible** (decision 21), and the vendor can retire the model snapshot.

## Next steps

These are v2.1 ideas, not commitments:
- Repair abstention erosion, checked against a fresh held-out set.
- Smaller chunks, at or below 128 tokens (decision 12).
- Hybrid lexical and dense retrieval, and reranking.
- A faithfulness check of claims against cited lines (decision 18).
- A second codebase and a larger held-out set.

## Credits and sources

- **Corpus:** [Franklindot04/ecommerce-api](https://github.com/Franklindot04/ecommerce-api), MIT license.
- **Implementation:** Claude Code wrote most of it, under my (Meena Periasamy's) review.
- **My work:** I wrote and verified the golden set, decided every rule in the decision log, and did all owner grading.
- **Sources:** see [`SOURCES.md`](SOURCES.md).

## License

MIT, Copyright (c) 2026 Meena Periasamy, for the code and documents written for this project ([`LICENSE`](LICENSE)). `corpus/` is third-party code under its own MIT licence ([`corpus/docs/LICENSE`](corpus/docs/LICENSE), Ajero Franklin).

## AI use

Claude Code wrote most of the implementation under my review, and Claude in chat (claude.ai) helped me plan the work, draft prompts for Claude Code, and critique drafts and results; who wrote what, with commit evidence, is in [`SOURCES.md`](SOURCES.md). For some borderline grading cases, I used ChatGPT as a second check before deciding; it never saw the judge's labels.

## Demo

Demo video: <https://drive.google.com/file/d/11SO6CRbecB8ntTbwVgMti7OKI-HNENG2/view?usp=sharing> (file `cite-and-seek-demo.mp4`, SHA-256 `63c55c23cd94c19088d03b9220778d021b88f0796ba914d94667652e10a6c1e1`, duration 4:56). Recorded at normal speed (7:08) and played back at 1.5× to fit the 5-minute limit; the video is not in this repository.
