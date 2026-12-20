"""One-time setup: download the embedding model and check its revision.

The agent loads the embedding model offline (HF_HUB_OFFLINE=1, agent contract section 1), so a
machine that has never downloaded it cannot run the agent or its offline-loading test. This script
downloads the tokenizer and model online, through the same two loaders the code uses, then checks
that the cached revision is the one the frozen runs used (decisions 25 and 27). It then loads the
retriever the way the agent does, offline, as an end-to-end check. It changes no project code.

Run once after `uv sync`:  uv run python scripts/fetch_model.py
"""

import os
import sys
from pathlib import Path

from huggingface_hub import snapshot_download

from cite_and_seek.corpus import MODEL_NAME, load_tokenizer
from cite_and_seek.embedding import MiniLMEmbedder

CORPUS_ROOT = Path(__file__).resolve().parent.parent / "corpus"
# The revision in the owner's cache, which every recorded run loaded (read from refs/main, 2026-12-20).
EXPECTED_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
# Dev query 1 (dev/dev_queries.txt, decision 7), the README's example; never a golden question.
SMOKE_QUERY = "What happens when a client exceeds the request limit?"


def main() -> None:
    for name in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE"):
        if os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on"):
            sys.exit(f"{name} is set; unset it for this one-time download")

    load_tokenizer()  # downloads the tokenizer files
    MiniLMEmbedder()  # downloads the model files

    # The offline loaders resolve the model through refs/main, so that is the revision to check.
    revision = Path(snapshot_download(MODEL_NAME, local_files_only=True)).name
    print(f"{MODEL_NAME} revision {revision}")
    if revision != EXPECTED_REVISION:
        sys.exit(f"FAIL: expected revision {EXPECTED_REVISION}; the cached model differs from the one "
                 f"the recorded runs used")

    from cite_and_seek.agent import tools  # imported late: it imports the CLI and the retriever stack
    hits = tools.load_retriever(CORPUS_ROOT).search(SMOKE_QUERY, 5)
    if len(hits) != 5:
        sys.exit(f"FAIL: offline retriever returned {len(hits)} hits, expected 5")
    print("offline load: OK")
    print("OK")


if __name__ == "__main__":
    main()
