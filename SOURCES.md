# Sources and credits

Who wrote what in this repository, and the licence of everything it uses. Every claim cites a committed file or a commit. To check a commit, run `git rev-parse --verify --quiet <hash>^{commit}`.

## What I wrote

I am Meena Periasamy.

- **Golden set.** I wrote and verified the golden question set. It was committed in `8cb8348` ("v0.0: corpus, golden eval set, incident scenarios, eval README"), under my account and with no Claude co-author trailer. The file is `evaluation/questions/golden_set.json`. Every golden answer was verified by direct code inspection (`CLAUDE.md`, Evaluation integrity).
- **Incident scenarios.** The 10 scenarios in `evaluation/synthetic_incidents/` were committed in the same commit, `8cb8348`, under my account and with no Claude co-author trailer. I reviewed the two warnings the strip script raised for SCN-04 and SCN-07 (`docs/decisions.md`, decision 2, Review).
- **Project rules and the decision log.** I decided every rule in the decision log. Many were proposed by Claude Code or by Claude in chat; each was adopted only on my approval, and the decision log records the choice. The Claude Code operating rules were committed in `bd05b95` ("Add CLAUDE.md project rules for Claude Code"), under my account and with no Claude co-author trailer. The decision log records choices made by me, for example:
  - the generator choices (`docs/decisions.md`, decisions 20 and 21, Choice);
  - the calibration sampling and acceptance rules, fixed before any agreement number was seen (decision 15).
- **Preregistered evaluation rules.**
  - v0.3: the abstention-prompt experiment, preregistered in decision 24 (commit `148cb17`).
  - v2.0: the agent comparison, preregistered in decision 26 (commit `ec0a2ea`).
  - My amendment adding prose refusals to both arms and the verdict tiers as paired gains, made before any agent run (decision 26, amendment dated 2026-12-18; commit `c50ddd1`).
- **Owner grading.**
  - The judge calibration labels for RAG answers: 15 of 15 agreed with the judge (decision 15, Outcome; commit `4b45d0a`).
  - The blind grading of the answers that flipped in v0.3 (decision 24, Owner check and Outcome).
  - The blind check of agent tuning answers: 16 of 17 agreed with the judge (`docs/RESULTS-v2.0.md`, section 9).
- **Blind prose-refusal review.** I reviewed the held-out answers of both arms, shuffled together without arm labels, before seeing the agent's judge output (`docs/RESULTS-v2.0.md`, section 8).
- **Human-gate decisions.** On 2026-12-20 I approved SCN-01, deferred SCN-04, refused SCN-03, and approved SCN-05 before changing one character of its saved answer. Each decision has a recorded reason (`docs/packet/evidence/gate-demonstration.md`, commit `377a95c`).

## What Claude contributed

Claude Code wrote most of the implementation under my review (`README.md`, Credits). The commit history supports this by directory. Every commit that touches each directory below carries the trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`:

- `src/cite_and_seek/`: the RAG pipeline and CLI. 41 of 41 commits; the first is `0f2e725`.
- `src/cite_and_seek/agent/`: the agent loop, tools, policy, budget, ledger, validator, and gate. 11 of 11 commits.
- `src/cite_and_seek/eval/`: the evaluation harness. 24 of 24 commits.
- `tests/`: 30 of 30 commits, including the failing contract tests written before the agent implementation (`cf1e581`).
- `scripts/`: 13 of 13 commits.

A trailer records that Claude co-authored a commit, not how much of it Claude wrote. To reproduce a count, run `git log --format='%(trailers:key=Co-Authored-By,valueonly)' -- <dir>`.

Claude in chat (claude.ai) helped me plan the work, draft prompts for Claude Code, and critique drafts and results. Those conversations are not in this repository. Everything Claude produced there reached the repository only through Claude Code commits or text I wrote and committed myself.

For some borderline grading cases, I used ChatGPT as a second check before deciding; it never saw the judge's labels.

## Third-party software and data

| Component | Use in this project | Licence | Where the licence was confirmed |
|---|---|---|---|
| [Franklindot04/ecommerce-api](https://github.com/Franklindot04/ecommerce-api) | The corpus: code, tests, migrations, and docs that the system answers questions about | MIT ("Copyright (c) 2025 Ajero Franklin") | `corpus/docs/LICENSE`, committed in `8cb8348` |
| `sentence-transformers/all-MiniLM-L6-v2`, revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` | Embedding model for retrieval and `semantic_search` (`docs/decisions.md`, decisions 4 and 25) | Apache-2.0 | `license:` field of the model card `README.md` in the local Hugging Face cache, at `models--sentence-transformers--all-MiniLM-L6-v2/snapshots/1110a243fdf4706b3f48f1d95db1a4f5529b4d41/` (not in this repository) |
| `anthropic` 1.12.0 | Client for the historical Haiku generator | MIT | Installed package metadata (`License`) |
| `google-genai` 2.33.0 | Client for the Gemini judge | Apache-2.0 | Installed package metadata (`License-Expression`) |
| `httpx` 0.28.1 | HTTP client for the Ollama generator | BSD-3-Clause | Installed package metadata (`License`) |
| `numpy` 2.5.3 | Vector index and cosine search | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | Installed package metadata (`License-Expression`) |
| `openai` 3.60.0 | Client for the generator and the agent | Apache-2.0 | Installed package metadata (`License-Expression`) |
| `python-dotenv` 1.2.4 | Loads API keys from `.env` | BSD-3-Clause | Installed package metadata (`License`) |
| `pyyaml` 6.0.3 | YAML parsing | MIT | Installed package metadata (`License`) |
| `sentence-transformers` 6.1.0 | Loads and runs the embedding model | Apache-2.0 | Installed package metadata (`License-Expression`) |
| `pytest` 9.1.1 (dev group) | Test suite | MIT | Installed package metadata (`License-Expression`) |

The dependencies are the direct ones in `pyproject.toml`. Versions are those installed from `uv.lock`. Licences were read on 2026-12-20 with:

```bash
uv run python -c "import importlib.metadata as m; [print(n, m.version(n), m.metadata(n).get('License-Expression') or m.metadata(n).get('License') or 'not stated in package metadata') for n in ['anthropic','google-genai','httpx','numpy','openai','python-dotenv','pyyaml','sentence-transformers','pytest']]"
```

### Hosted models

These are used through each provider's API under its terms of service. No licence file for them is in this repository.

| Model | Provider | Use | Record |
|---|---|---|---|
| `gpt-5.4-mini-2026-03-17` | OpenAI | Generator for RAG and the agent | `docs/decisions.md`, decision 21 |
| `gemini-3.6-flash` | Google | LLM judge | `docs/decisions.md`, decision 14 |
| `claude-haiku-4-5-20251001` (Claude Haiku 4.5) | Anthropic | Historical generator, v0.1 and the first v0.2 run | `docs/decisions.md`, decision 9 |

I did not check each provider's data-retention terms for this file. Two related settings are recorded elsewhere:
- **Gemini:** decision 14 records a judgment on the free tier's data-use terms, and the later move to a paid tier.
- **OpenAI:** decision 21 sets `store` to false on every request.
