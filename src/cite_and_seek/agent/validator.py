"""Validation of propose_answer() (contract section 8)."""

import re
from dataclasses import dataclass

from cite_and_seek.agent.ledger import Ledger
from cite_and_seek.eval.answer_checks import CITATION
from cite_and_seek.path_map import UnmappedPathError, to_source_path

# One item of the citations list: the inline form without brackets (CITATION, v02 rule 2).
CITATION_ITEM = re.compile(r"([^\[\]\s:]+):(\d+)-(\d+)")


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


def _dedupe(items):
    return tuple(dict.fromkeys(items))


def validate(answer: str, citations: list[str], ledger: Ledger) -> ValidationResult:
    """Format: non-empty answer, at least one citation, every item `path:start-end` with
    1 <= start <= end, and the inline [path:start-end] set equal to the citations list.
    Evidence: every citation within read ranges of the ledger. Paths: every cited path
    maps through path_map.to_source_path."""
    errors: list[str] = []
    parsed: list[Citation] = []
    for item in citations:
        match = CITATION_ITEM.fullmatch(item.strip())
        if match is None:
            errors.append("format")
            continue
        parsed.append(Citation(match.group(1), int(match.group(2)), int(match.group(3))))
    inline = {Citation(m.group(1), int(m.group(2)), int(m.group(3))) for m in CITATION.finditer(answer)}

    if not answer.strip() or not citations:
        errors.append("format")
    if any(c.start < 1 or c.end < c.start for c in parsed):
        errors.append("format")
    if inline != set(parsed):
        errors.append("format")

    parsed_unique = _dedupe(parsed)
    if any(not ledger.is_read(c.path, c.start, c.end) for c in parsed_unique):
        errors.append("not_read")
    source: list[Citation] = []
    for c in parsed_unique:
        try:
            source.append(Citation(to_source_path(c.path), c.start, c.end))
        except UnmappedPathError:
            errors.append("unmapped_path")

    errors = list(_dedupe(errors))
    return ValidationResult(ok=not errors, errors=tuple(errors), citations=parsed_unique,
                            source_citations=tuple(source) if "unmapped_path" not in errors else ())
