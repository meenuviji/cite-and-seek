"""Evidence ledger: the agent's only state (contract section 6). Stub."""

from dataclasses import dataclass

from cite_and_seek.corpus import Chunk


@dataclass(frozen=True)
class Entry:
    corpus_path: str
    start: int  # 1-indexed, inclusive
    end: int  # inclusive
    kind: str  # "read" or "seen"
    sha256: str  # SHA-256 of the returned text, lines joined with "\n", UTF-8


class Ledger:
    def __init__(self) -> None:
        raise NotImplementedError

    def record_read(self, corpus_path: str, start: int, end: int, text: str) -> Entry:
        """A read_file result."""
        raise NotImplementedError

    def record_chunk(self, chunk: Chunk) -> Entry:
        """A semantic_search chunk; counts as read."""
        raise NotImplementedError

    def record_seen(self, corpus_path: str, line: int, text: str) -> Entry:
        """A grep hit; seen, never read."""
        raise NotImplementedError

    def entries(self) -> tuple[Entry, ...]:
        raise NotImplementedError

    def is_read(self, corpus_path: str, start: int, end: int) -> bool:
        """True if every line start..end of corpus_path lies in some read range."""
        raise NotImplementedError
