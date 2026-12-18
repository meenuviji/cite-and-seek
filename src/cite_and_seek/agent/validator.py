"""Validation of propose_answer() (contract section 8). Stub."""

from dataclasses import dataclass

from cite_and_seek.agent.ledger import Ledger


@dataclass(frozen=True)
class Citation:
    path: str
    start: int
    end: int


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    errors: tuple[str, ...]  # kinds: "format", "not_read", "unmapped_path"
    citations: tuple[Citation, ...]  # corpus-relative, as cited
    source_citations: tuple[Citation, ...]  # mapped through path_map.py


def validate(answer: str, citations: list[str], ledger: Ledger) -> ValidationResult:
    """Format: non-empty answer, at least one citation, every item `path:start-end` with
    1 <= start <= end, and the inline [path:start-end] set equal to the citations list.
    Evidence: every citation within read ranges of the ledger. Paths: every cited path
    maps through path_map.to_source_path."""
    raise NotImplementedError
