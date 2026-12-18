"""The five model-facing tools (contract section 3). Run only after policy and budget allow.

Deadlines are checked cooperatively (contract section 5): grep before each file, semantic_search and
read_file before they start. No thread or signal interruption.
"""

import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from cite_and_seek.agent.policy import resolve_in_corpus
from cite_and_seek.cli import DEFAULT_K, build_retriever
from cite_and_seek.retrieval import Hit, Retriever

GREP_MAX_HITS = 20


class ToolTimeout(Exception):
    """A cooperative deadline check found the deadline passed; the loop halts with wallclock."""


class ToolError(Exception):
    """The call passed the policy but cannot be served, e.g. a missing file. Not a refusal."""


Clock = Callable[[], float]


@dataclass(frozen=True)
class GrepHit:
    path: str  # corpus-relative
    line: int  # 1-indexed
    text: str  # that one line, without its newline


@dataclass(frozen=True)
class GrepResult:
    hits: tuple[GrepHit, ...]  # at most 20, path then line order
    total: int  # all matches, before truncation


@dataclass(frozen=True)
class FileLines:
    path: str
    start: int
    end: int
    lines: tuple[str, ...]


def _check_deadline(deadline: float | None, clock: Clock, tool: str) -> None:
    if deadline is not None and clock() >= deadline:
        raise ToolTimeout(f"{tool}: deadline passed")


def _searchable_files(corpus_root: Path, excluded_paths: frozenset[str]) -> list[tuple[str, Path]]:
    """(corpus-relative path, file) for every non-hidden file that resolves inside the corpus root
    and is not excluded, sorted by path. Symlinks that resolve outside are skipped, not followed."""
    root = corpus_root.resolve()
    files = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        target = resolve_in_corpus(root, relative)
        if target is None or target in excluded_paths or not path.is_file():
            continue
        if any(part.startswith(".") for part in Path(relative).parts):
            continue
        files.append((relative, path))
    return files


def grep(corpus_root: Path, pattern: str, *, excluded_paths: frozenset[str] = frozenset(),
         deadline: float | None = None, clock: Clock = time.monotonic) -> GrepResult:
    """Case-insensitive literal search. Never follows a path that resolves outside corpus_root.
    Checks the deadline before each file (cooperative; no thread or signal interruption)."""
    needle = pattern.casefold()
    hits: list[GrepHit] = []
    total = 0
    for relative, path in _searchable_files(corpus_root, excluded_paths):
        _check_deadline(deadline, clock, "grep")
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if needle in line.casefold():
                total += 1
                if len(hits) < GREP_MAX_HITS:
                    hits.append(GrepHit(relative, number, line))
    return GrepResult(tuple(hits), total)


def read_file(corpus_root: Path, path: str, start: int, end: int, *, deadline: float | None = None,
              clock: Clock = time.monotonic) -> FileLines:
    """Checks the deadline before starting. A range past the end stops at the last line."""
    _check_deadline(deadline, clock, "read_file")
    relative = resolve_in_corpus(corpus_root, path)
    if relative is None:  # the policy refuses this first; checked again here as a guard
        raise ToolError(f"path {path!r} is outside the corpus root")
    file = corpus_root.resolve() / relative
    if not file.is_file():
        raise ToolError(f"no such file in the corpus: {relative}")
    lines = file.read_text(encoding="utf-8").splitlines()
    if start > len(lines):
        raise ToolError(f"{relative} has {len(lines)} lines; start {start} is past the end")
    last = min(end, len(lines))
    return FileLines(relative, start, last, tuple(lines[start - 1:last]))


def semantic_search(retriever: Retriever, query: str, *, deadline: float | None = None,
                    clock: Clock = time.monotonic) -> list[Hit]:
    """The existing retriever with v1.0's k = 5. Checks the deadline before starting."""
    _check_deadline(deadline, clock, "semantic_search")
    return retriever.search(query, DEFAULT_K)


def _force_offline() -> None:
    """HF_HUB_OFFLINE is read once, when huggingface_hub is imported, so setting the environment
    variable alone does not reach a library that is already loaded; set the module flag too."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import huggingface_hub.constants
    huggingface_hub.constants.HF_HUB_OFFLINE = True


def load_retriever(corpus_root: Path) -> Retriever:
    """The frozen v1.0 retriever (decision 25), built by the same function the evaluation harness
    uses (cli.build_retriever), offline."""
    _force_offline()
    return build_retriever(corpus_root)
