"""The five model-facing tools (contract section 3). Run only after policy and budget allow. Stub."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from cite_and_seek.retrieval import Hit, Retriever


class ToolTimeout(Exception):
    """A cooperative deadline check found the deadline passed; the loop halts with wallclock."""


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


def grep(corpus_root: Path, pattern: str, *, excluded_paths: frozenset[str] = frozenset(),
         deadline: float | None = None, clock: Clock = time.monotonic) -> GrepResult:
    """Case-insensitive literal search. Never follows a path that resolves outside corpus_root.
    Checks the deadline before each file (cooperative; no thread or signal interruption)."""
    raise NotImplementedError


def read_file(corpus_root: Path, path: str, start: int, end: int, *, deadline: float | None = None,
              clock: Clock = time.monotonic) -> FileLines:
    """Checks the deadline before starting. A range past the end stops at the last line."""
    raise NotImplementedError


def semantic_search(retriever: Retriever, query: str, *, deadline: float | None = None,
                    clock: Clock = time.monotonic) -> list[Hit]:
    """The existing retriever with v1.0's k = 5. Checks the deadline before starting."""
    raise NotImplementedError


def load_retriever(corpus_root: Path) -> Retriever:
    """Build the v1.0 retriever offline (HF_HUB_OFFLINE=1, TRANSFORMERS_OFFLINE=1)."""
    raise NotImplementedError
