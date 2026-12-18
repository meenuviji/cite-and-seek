"""Evidence ledger: the agent's only state (contract section 6)."""

import hashlib
from dataclasses import dataclass

from cite_and_seek.corpus import Chunk

READ = "read"
SEEN = "seen"


@dataclass(frozen=True)
class Entry:
    corpus_path: str
    start: int  # 1-indexed, inclusive
    end: int  # inclusive
    kind: str  # "read" or "seen"
    sha256: str  # SHA-256 of the returned text, lines joined with "\n", UTF-8


def content_hash(lines: list[str] | tuple[str, ...]) -> str:
    """SHA-256 of the lines joined with "\\n", UTF-8 (contract section 6)."""
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


class Ledger:
    def __init__(self) -> None:
        self._entries: list[Entry] = []

    @classmethod
    def from_entries(cls, entries) -> "Ledger":
        """Rebuild a saved ledger, e.g. for the gate's review of a stored answer."""
        ledger = cls()
        ledger._entries = list(entries)
        return ledger

    def _add(self, corpus_path: str, start: int, end: int, kind: str, lines: list[str]) -> Entry:
        """Each range is recorded once: an entry identical in path, range, kind and hash is not added
        again. A repeat whose hash differs is kept, so the gate's hash check still sees it."""
        entry = Entry(corpus_path, start, end, kind, content_hash(lines))
        if entry not in self._entries:
            self._entries.append(entry)
        return entry

    def record_read(self, corpus_path: str, start: int, end: int, text: str) -> Entry:
        """A read_file result."""
        return self._add(corpus_path, start, end, READ, text.split("\n"))

    def record_chunk(self, chunk: Chunk) -> Entry:
        """A semantic_search chunk; counts as read. Hashed by its lines, so a chunk and a read_file
        of the same range hash the same."""
        return self._add(chunk.corpus_path, chunk.start_line, chunk.end_line, READ, chunk.text.splitlines())

    def record_seen(self, corpus_path: str, line: int, text: str) -> Entry:
        """A grep hit; seen, never read."""
        return self._add(corpus_path, line, line, SEEN, [text])

    def entries(self) -> tuple[Entry, ...]:
        return tuple(self._entries)

    def is_read(self, corpus_path: str, start: int, end: int) -> bool:
        """True if every line start..end of corpus_path lies in some read range."""
        if start < 1 or end < start:
            return False
        ranges = sorted((e.start, e.end) for e in self._entries
                        if e.kind == READ and e.corpus_path == corpus_path)
        covered_to = start - 1  # lines start..covered_to are covered
        for range_start, range_end in ranges:
            if range_start > covered_to + 1:
                break  # line covered_to + 1 is in a gap; later ranges start later still
            covered_to = max(covered_to, range_end)
        return covered_to >= end
