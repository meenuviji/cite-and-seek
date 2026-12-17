"""Run IDs and the run configuration recorded with every result (L11, L15)."""

import hashlib
import json
import os
import platform
import subprocess
from datetime import UTC, datetime
from importlib.metadata import version

from cite_and_seek.cli import DEFAULT_K
from cite_and_seek.corpus import CHUNK_TOKENS, MODEL_NAME
from cite_and_seek.eval import REPO_ROOT
from cite_and_seek.eval.golden import SPLIT_PATH
from cite_and_seek.generation import DEFAULT_GENERATOR, generation_config

RESULTS_DIR = REPO_ROOT / "results"
REPORTS_DIR = REPO_ROOT / "reports" / "runs"


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True,
                          text=True, check=True).stdout.rstrip()  # rstrip: porcelain lines can start with a space


# Official results wait here, uncommitted, for the final results commit; they are not code.
ALLOWED_UNCOMMITTED_PREFIX = "results/"


class DirtyTreeError(RuntimeError):
    """Raised when an eval run would start from uncommitted code."""


def dirty_paths(porcelain: str) -> list[str]:
    """Paths from `git status --porcelain` that block a run (tracked or untracked)."""
    paths = []
    for line in porcelain.splitlines():
        path = line[3:].split(" -> ")[-1].strip('"')
        if not path.startswith(ALLOWED_UNCOMMITTED_PREFIX):
            paths.append(path)
    return paths


def require_clean_tree() -> str:
    """Refuse to run unless every change is committed, so each result traces to a commit."""
    blocking = dirty_paths(_git("status", "--porcelain"))
    if blocking:
        raise DirtyTreeError(
            f"refusing to run: {len(blocking)} uncommitted path(s): {blocking}. Commit first.")
    return _git("rev-parse", "HEAD")


def new_run_id(stage: str) -> str:
    return f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{stage}-{_git('rev-parse', '--short', 'HEAD')}"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sysctl(name: str) -> str:
    return subprocess.run(["sysctl", "-n", name], capture_output=True, text=True,
                          check=True).stdout.strip()


def machine() -> dict:
    """Chip and RAM, so latency figures can be read against the hardware (decision 20)."""
    if platform.system() == "Darwin":
        chip, ram_bytes = _sysctl("machdep.cpu.brand_string"), int(_sysctl("hw.memsize"))
    else:
        chip = platform.processor() or platform.machine()
        ram_bytes = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    return {"chip": chip, "ram_gb": round(ram_bytes / 2**30, 1), "os": platform.platform()}


def run_config(generation: dict | None = None, **extra) -> dict:
    """`generation` defaults to the default generator; stages that generate or judge pass their own."""
    split = json.loads(SPLIT_PATH.read_text(encoding="utf-8"))
    return {
        "git_commit": _git("rev-parse", "HEAD"),
        "clean_tree_enforced": True,
        "git_dirty": bool(dirty_paths(_git("status", "--porcelain"))),
        "split": {"seed": split["seed"], "file_sha256": hashlib.sha256(SPLIT_PATH.read_bytes()).hexdigest(),
                  "golden_sha256": split["golden_sha256"]},
        "embedding_model": MODEL_NAME,
        "chunk_tokens": CHUNK_TOKENS,
        "retriever": "dense, numpy brute-force cosine",
        "pipeline_k": DEFAULT_K,
        "generation": generation or generation_config(DEFAULT_GENERATOR),
        "machine": machine(),
        "versions": {"python": platform.python_version(),
                     **{name: version(name) for name in
                        ("sentence-transformers", "numpy", "torch", "anthropic", "openai",
                         "google-genai", "httpx")}},
        **extra,
    }


def write_results(run_id: str, payload: dict) -> str:
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"{run_id}.json"
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return str(path.relative_to(REPO_ROOT))
