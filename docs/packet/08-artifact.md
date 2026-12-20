# 08. Artifact

**Repository:** https://github.com/meenuviji/cite-and-seek, branch `main`, tags `v0.0` to `v2.0`.
**Entry point:** [`README.md`](../../README.md), sections [How to run](../../README.md#how-to-run) and [Troubleshooting](../../README.md#troubleshooting).

## Toolchain

| Tool | Version | Source |
|---|---|---|
| git | any; 2.54.0 on the owner's machine | `git --version`, 2026-12-20 |
| uv | build backend pinned to `uv_build>=0.12.23,<0.13.0`; 0.12.23 on the owner's machine; no minimum tested | [`pyproject.toml`](../../pyproject.toml), [`evidence/fresh-clone.md`](evidence/fresh-clone.md#not-tested) |
| Python | 3.12, installed by uv (3.12.15 in the fresh clone) | [`docs/decisions.md`](../decisions.md#8-environment), [`evidence/fresh-clone.md`](evidence/fresh-clone.md#second-attempt-passed) |
| Python dependencies | Locked in `uv.lock`; direct ones listed with licences | [`uv.lock`](../../uv.lock), [`SOURCES.md`](../../SOURCES.md#third-party-software-and-data) |
| Embedding model | `sentence-transformers/all-MiniLM-L6-v2`, revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, about 90 MB, checked by the fetch script | [`scripts/fetch_model.py`](../../scripts/fetch_model.py) |
| OpenAI API key | Optional, only to run the agent | [`README.md`](../../README.md#optional-run-the-agent-needs-your-own-openai-api-key) |

## Commands from a fresh clone

These are the commands in [`README.md`](../../README.md#install-and-test-no-api-key-needed), unchanged.

Install uv if needed, then open a new terminal:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Install and test, no API key needed:

```bash
git clone https://github.com/meenuviji/cite-and-seek.git
cd cite-and-seek
uv sync
uv run python scripts/fetch_model.py
uv run pytest -q
```

Expected: the fetch script ends with

```
sentence-transformers/all-MiniLM-L6-v2 revision 1110a243fdf4706b3f48f1d95db1a4f5529b4d41
offline load: OK
OK
```

and pytest prints `496 passed`.

Optional, with your own key in `.env` as `OPENAI_API_KEY=…`:

```bash
uv run cite-and-seek agent ask --dev 1
uv run cite-and-seek agent gate review <answer_id>
uv run cite-and-seek agent post <answer_id>
```

## What was verified

- **Owner fresh clone (human observation, 2026-12-20):** clone at `a970d1b`, empty Hugging Face cache, no `.env`. `uv sync` installed CPython 3.12.15 and 71 packages; the fetch script printed the three lines above; `477 passed in 2.06s`. An earlier attempt failed because `scripts/fetch_model.py` had not yet been pushed ([`evidence/fresh-clone.md`](evidence/fresh-clone.md)).
- **Stranger run (human observation, relayed, 2026-12-20):** a person who did not help build the project followed the README from a clone at `da90e28` and reported no blocking step. He did not report the test result. Two README edits followed, in `f46e4d4` ([`STRANGER-RUN.md`](../../STRANGER-RUN.md)).
- **Test suite on the owner's machine (fixture output, 2026-12-20):** `477 passed in 2.08s` at `f46e4d4`, then `496 passed in 1.73s` with the documentation link test added ([`07-evidence.md`](07-evidence.md#commands-and-results), rows 1 and 1a).

## Not verified

- `agent ask` from a fresh clone (needs an API key) ([`evidence/fresh-clone.md`](evidence/fresh-clone.md#not-tested)).
- Linux, Windows and Intel Macs. Verified on macOS on Apple silicon only.
- The uv install step by a stranger: uv was already installed ([`STRANGER-RUN.md`](../../STRANGER-RUN.md#not-reported-so-not-claimed)).
- Re-running the evaluation: needs `OPENAI_API_KEY` and `GEMINI_API_KEY`, and the held-out agent run refuses to run a second time by design ([`05-gates.md`](05-gates.md#pre-run-gates)).

`STRANGER-RUN.md` was untracked when this draft was written; it must be committed before a fresh clone contains it.
