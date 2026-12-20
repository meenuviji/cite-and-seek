# Cite & Seek

Evaluation-first retrieval-augmented generation (RAG) for question answering over a real codebase. Cite & Seek answers questions about an open-source ecommerce API ([Franklindot04/ecommerce-api](https://github.com/Franklindot04/ecommerce-api), MIT) from its source code, tests, migrations, and documentation, cites the file and line range behind every claim, and abstains explicitly when the retrieved context does not contain the answer.

The point of the project is the measurement, not the pipeline. Every component is meant to earn its place through a measured result on a fixed evaluation set, and the commit history is the experiment log.

## Why evaluation-first

RAG systems are easy to build and hard to trust. Changes that feel like improvements (bigger chunks, more context, a reranker) often move nothing, or quietly trade correctness for confident wrong answers. This project inverts the usual order:

1. **The test set came first.** A golden set of 53 questions (45 answerable, 8 deliberately unanswerable) and 10 synthetic incident scenarios were written, verified by direct code inspection, and frozen at tag `v0.0`, before any retrieval code existed.
2. **One variable per change.** Each checkpoint changes exactly one thing, so a metric delta can be attributed to it.
3. **Abstention is a headline metric.** "I don't know" is scored as a correct answer to an unanswerable question and as a failure on an answerable one, so a system cannot look good by always answering.
4. **No orchestration frameworks.** Retrieval, embedding, and generation sit behind small hand-written interfaces so every step is inspectable and swappable.

## Architecture

```
corpus/ ──► loader ──► line-aligned chunker ──► MiniLM embeddings ──► numpy brute-force index
                       (~200 tokens, no overlap,        (all-MiniLM-L6-v2,       (exact cosine search)
                        path + line range per chunk)     normalized vectors)
question ──► embed ──► top-k chunks (k = 5) ──► GPT-5.4 mini ──► answer with [path:start-end] citations
                                                (temperature 0)     or "ABSTAIN: <what is missing>"
```

- **Loader** reads only files under `corpus/` and refuses any path that resolves elsewhere.
- **Chunker** packs whole lines into chunks of at most 200 tokens of the embedding model's tokenizer (202 with special tokens, under the model's 256-token limit), so every chunk has an exact line range.
- **Paths**: each chunk carries its corpus path and its upstream repository path; citations use the upstream path. The mapping is an explicit table derived from the code's imports and the upstream Alembic config, and 24 of the corpus files are verified byte-identical to upstream, so cited line ranges are real upstream line ranges.
- **Retrieval**: `all-MiniLM-L6-v2` sentence embeddings with exact cosine search behind `Embedder`, `VectorIndex`, and `Retriever` interfaces.
- **Generation**: `gpt-5.4-mini-2026-03-17` (pinned snapshot) through the OpenAI Responses API at temperature 0 with reasoning effort `none`, with a zero-shot prompt that answers only from the retrieved chunks, cites each claim, and abstains with a fixed `ABSTAIN:` marker so abstention is detected by a string check, not a model call. Every run checks before any answer that its prompts fit the context window and that its upper-bound cost is under $3. A local Ollama model (`qwen2.5:7b-instruct`) and Claude Haiku 4.5 stay selectable with `--generator ollama` or `--generator haiku`.
- **Evaluation harness** (`src/cite_and_seek/eval/`): split loader, path normalization, retrieval metrics, answer checks, and an LLM judge (`gemini-3.6-flash`, temperature 0, JSON-schema output) from a different model family than the generator.

## How to run

Requirements: Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run python scripts/fetch_model.py   # once: download all-MiniLM-L6-v2 and check its revision
```

API keys go in `.env` at the repository root (gitignored):

```
OPENAI_API_KEY=...      # generation (ask, eval run; default generator)
GEMINI_API_KEY=...      # LLM judge (eval judge)
ANTHROPIC_API_KEY=...   # only for --generator haiku
```

Retrieval and generation:

```bash
uv run cite-and-seek search "What happens when a client exceeds the request limit?"      # top-5 chunks, no LLM
uv run cite-and-seek ask "What happens when a client exceeds the request limit?"         # cited answer or explicit abstention
```

Evaluation (tuning split by default; every run refuses to start on uncommitted code and records the git SHA):

```bash
uv run cite-and-seek eval check         # load golden set and incidents, normalize paths
uv run cite-and-seek eval retrieval     # hit@k, recall@k, MRR at k = 1, 3, 5, 10
uv run cite-and-seek eval run           # generate answers; abstention, citation, cost, latency
uv run cite-and-seek eval judge         # LLM-judge correctness of the latest run
uv run cite-and-seek eval run --closed-book && uv run cite-and-seek eval judge --closed-book                      # abstention discipline
uv run cite-and-seek eval run --closed-book-knowledge && uv run cite-and-seek eval judge --closed-book-knowledge  # RAG gain baseline
uv run cite-and-seek eval incidents     # incident retrieval, leave-one-out by file
uv run cite-and-seek eval dev-overlap   # dev-query similarity to golden questions
uv run pytest -q                        # unit tests (synthetic fixtures only)
```

Aggregates go to `results/` (committed). Per-question detail goes to `reports/` (gitignored).

## Baseline results (v0.2)

Tuning split (42 questions: 36 answerable, 6 unanswerable). Proportions show count/n with a 95% Wilson interval; recall and MRR are means with a 95% bootstrap interval; RAG gain is a paired difference with a 95% Newcombe hybrid score interval. RAG correctness is judged by a calibrated judge (15/15 agreement with the owner's labels, decision 15); closed-book judge rows and RAG gain stay uncalibrated. Full table, configuration, and caveats: [`results/v0.2-summary.md`](results/v0.2-summary.md).

| Area | Metric | Value (95% interval) |
|---|---|---|
| Retrieval | hit@5 (pipeline k) | 31/36 = 0.861 [0.71, 0.94] |
| Retrieval | recall@5 | 0.838 [0.71, 0.94] |
| Retrieval | MRR@5 | 0.508 [0.40, 0.61] |
| Retrieval | hit@1 / hit@10 | 9/36 = 0.250 [0.14, 0.41] / 34/36 = 0.944 [0.82, 0.98] |
| Abstention | Correct abstention (unanswerable) | 6/6 = 1.000 [0.61, 1.00] |
| Abstention | False abstention (answerable) | 8/36 = 0.222 [0.12, 0.38] |
| Abstention | Format violations (of abstentions) | 0/14 = 0.000 [0.00, 0.22] |
| Citations | Citation validity (exact match to a retrieved chunk) | 46/46 = 1.000 [0.92, 1.00] |
| Citations | Answers with an invalid citation | 0/28 = 0.000 [0.00, 0.12] |
| Correctness | Correct, of all answerable (calibrated judge) | 23/36 = 0.639 [0.48, 0.78] |
| Correctness | Correct or partial, of all answerable (calibrated judge) | 25/36 = 0.694 [0.53, 0.82] |
| Closed-book, own knowledge | Correct, of all answerable (uncalibrated judge) | 7/36 = 0.194 [0.10, 0.35] |
| Closed-book, own knowledge | **RAG gain** (paired difference in correct rate, uncalibrated judge) | +0.444 [0.20, 0.63]; RAG only 20, closed-book only 4 |
| Closed-book, abstention instruction | Refused without evidence, answerable / unanswerable | 36/36 = 1.000 [0.90, 1.00] / 6/6 = 1.000 [0.61, 1.00] |
| Incidents (separate set) | hit@5, leave-one-out by file | 7/10 = 0.700 [0.40, 0.89] |
| Cost / latency | Generation, 42 questions | $0.041 total ($0.001 per question); median 1.03 s per answer |

Generator: `gpt-5.4-mini-2026-03-17`, the official v0.2 baseline (decision 21). An earlier partial run on Claude Haiku 4.5 is kept in the summary as a labeled historical run; it used a different generator and is not comparable.

What the baseline shows: retrieval usually finds the right file within five chunks but rarely ranks it first. The generator never answered an unanswerable question and every citation matched a retrieved chunk, but it abstained on 8 of 36 answerable questions, 5 of them with a correct file in its top five chunks. Closed-book there are two variants (decision 22). Told to abstain unless it knows, the same model refused every question, which measures abstention discipline, not knowledge. Told the repository name and asked to answer from its own knowledge, it got 7 of 36 right, so retrieval adds 0.44 in correct rate (20 questions right only with retrieval, 4 right only without). Ranking and false abstention are the targets for v0.3 onward.

## Evaluation integrity

The golden set and incident scenarios were frozen at `v0.0` and are protected by editor deny rules, plus a `git diff --quiet v0.0` check the owner runs before every push; the agent that writes the code cannot read the golden set, the incident originals, or the per-question reports. Fifteen leakage controls (L1–L15 in [`docs/decisions.md`](docs/decisions.md)) keep ground truth out of everything tunable: the corpus copies of incidents are stripped of their answers and root-cause fields; only the grader reads ground truth and it prints aggregates and IDs only; prompt examples may come only from a separate developer-written dev set; only aggregates are committed; and each experiment is preregistered. A fixed-seed split holds out 11 of the 53 questions, untouched until the v1.0 run. A closed-book baseline (the same model with no retrieval, told the repository name and asked to answer from its own knowledge) measures what retrieval actually adds and would reveal contamination if future models learn the public test set.

## Known limitations

- **Small sample.** 42 tuning questions, of which only 6 are unanswerable: one abstention moves that rate by about 17 points, so intervals are wide and are always reported.
- **Public test set.** The golden set is in this public repository, so future models may train on it; the own-knowledge closed-book baseline is the guard.
- **No faithfulness metric.** The judge scores agreement with the reference answer, not whether each claim is supported by the retrieved chunks; citation validity checks only that a citation points at a retrieved chunk.
- **Narrow judge calibration.** The judge agreed with the owner on 15 of 15 RAG answers (Wilson lower bound 0.80), but only 3 of those were answers the owner labelled incorrect, and the labels come from one grading pass by one grader. The sample held only RAG answers and one partial, so closed-book judge numbers and RAG gain stay labeled uncalibrated.
- **Closed-book answers are not attributed.** The own-knowledge baseline was correct on 7 of 36 questions; the judge cannot tell whether that comes from knowing this repository, from the public golden set, or from conventions common to similar APIs. A rise on a later model is the signal to watch.
- **Hosted generation is not bit-reproducible.** Temperature 0 on a hosted API with no seed parameter; a rerun may differ slightly.
- **Incident scenario SCN-07** describes a symptom that hints at its own cause, so its retrieval score is likely optimistic.

## Roadmap

- **v0.3** Chunking experiments, one variable at a time, starting with chunk sizes at or below 128 tokens (the embedding model's training length).
- **v0.4** Hybrid lexical + dense search and reranking, kept only if they improve the measured baseline.
- **v0.5** Cost and latency profiling; abstention behavior.
- **v1.0** One run on the held-out split, deployment, and an experiment-log writeup.

Design decisions and their rationale are logged in [`docs/decisions.md`](docs/decisions.md).
