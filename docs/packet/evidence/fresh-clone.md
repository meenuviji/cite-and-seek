# Fresh-clone test: from `git clone` to a passing test suite

This checks that a stranger can go from `git clone` to a passing test suite with only the documented commands. The agent loads the embedding model offline (`HF_HUB_OFFLINE=1`, agent contract section 1), so a machine that has never downloaded `all-MiniLM-L6-v2` cannot load it. `scripts/fetch_model.py` (commit `a970d1b`) is the one-time setup step that downloads it, through the same loaders the code uses, and checks its version.

**Result: the clone installed, downloaded the model at the pinned version, and passed all 477 tests, with an empty Hugging Face cache and no API key.**

## Code inspection (2026-12-20, by the coding agent)

Why a setup step is needed:
- The agent's retriever forces offline loading before it loads the tokenizer and the model (`_force_offline` in `src/cite_and_seek/agent/tools.py`). With no cached model, both loads fail.
- One test exercises that path: `tests/test_agent_tools.py::test_retriever_loads_with_no_network`. It needs the real model in the cache.
- The model version was not pinned anywhere. `scripts/fetch_model.py` checks that the cached version is `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, the version in the owner's cache that the recorded runs loaded. The owner read that value from their own cache's `refs/main` on 2026-12-20.

Before writing the script, the coding agent ran the test suite on the owner's machine with `HF_HOME` set to an empty folder: 1 failed (`test_retriever_loads_with_no_network`, `OSError: We couldn't connect to 'https://huggingface.co' to load the files, and couldn't find them in the cached files.`), 476 passed. With the normal cache, 477 passed.

## Human observation: owner-run fresh clone (2026-12-20)

Run by the owner in their own terminal, with an empty Hugging Face cache and no `.env`.

### First attempt: failed

Run before `scripts/fetch_model.py` was pushed, with the same command as below. It failed with:

```
can't open file .../scripts/fetch_model.py
```

A clone contains only what is on GitHub. The script existed only in the local working tree at the time, so the clone did not have it. This is the failure a stranger would have hit.

### Second attempt: passed

Run after `a970d1b` was pushed to `main`. The clone's commit was not recorded in the output.

```
rm -rf /tmp/cs-fresh /tmp/cs-fresh-hf && git clone https://github.com/meenuviji/cite-and-seek.git /tmp/cs-fresh && cd /tmp/cs-fresh && export HF_HOME=/tmp/cs-fresh-hf && uv sync && uv run python scripts/fetch_model.py && uv run pytest -q
```

Observed:
- `uv sync`: CPython 3.12.15; 71 packages installed.
- `scripts/fetch_model.py`: the model downloaded, then:
  ```
  sentence-transformers/all-MiniLM-L6-v2 revision 1110a243fdf4706b3f48f1d95db1a4f5529b4d41
  offline load: OK
  OK
  ```
- `pytest -q`:
  ```
  477 passed in 2.06s
  ```

`HF_HOME=/tmp/cs-fresh-hf` pointed the Hugging Face cache at a new, empty folder, so the model came from the network, not from the owner's existing cache.

## Not tested

- **An `agent ask` run from the clone.** It needs an `OPENAI_API_KEY` in `.env`. The documented next step is `uv run cite-and-seek agent ask --dev 1`.
- **Any platform other than macOS on an Apple M5.** Linux, Windows, and Intel Macs were not tried.
- **Older uv versions.** Nothing states a minimum; the project's build backend is pinned to `uv_build>=0.12.23,<0.13.0`.

## Amendment, 2026-12-20

Added after the run to record two facts the original entry did not state. Label: human observation, 2026-12-20.

- The fresh clone was at commit a970d1b ("Fresh-clone setup: pinned model download with revision check (no agent change)"). I confirmed this by running git -C /tmp/cs-fresh log --oneline -1 in my own terminal.
- The fresh clone contained no .env file. I confirmed this by running ls -a /tmp/cs-fresh | grep -c '^\.env$', which printed 0.

So the 477 passing tests ran from a fresh clone with no .env file present.

## Second fresh-clone test, 2026-12-20

Label: human observation, 2026-12-20. Run by the owner in their own terminal, with `HF_HOME` pointing at a new, empty folder, from a clone at `72bce60` ("Corrections from the external review …"). The test count is 497 instead of 477 because the documentation link test (`9e77be6`) added 19 tests, and one more once `FRICTIONAL.md` existed (`cf3c33e`).

Output, exactly as printed:

```
sentence-transformers/all-MiniLM-L6-v2 revision 1110a243fdf4706b3f48f1d95db1a4f5529b4d41
offline load: OK
OK
497 passed in 2.41s
72bce60 (HEAD -> main, origin/main, origin/HEAD) Corrections from the external review (decision 28 owner check, arm differences, sub-claim (a), guard strength, noise floor, timing claims, citation metric, leakage limit, contract status, retention, test count)
0
```

The last line is the count of `.env` files in the clone. So the clone at `72bce60` installed, downloaded the model at the pinned version from an empty cache, and passed all 497 tests, with no `.env` present.
