"""propose_answer() validation (contract section 8). The loop's retry is tested in test_agent_loop.py."""

import pytest

from agent_fakes import chunk
from cite_and_seek.agent.ledger import Ledger
from cite_and_seek.agent.validator import Citation, validate


def read_ledger() -> Ledger:
    ledger = Ledger()
    ledger.record_read("code/orders.py", 1, 20, "\n".join(["x"] * 20))
    return ledger


def test_citations_within_read_ranges_pass_and_map_to_source_paths():
    result = validate("Orders cap items at 50 [code/orders.py:2-2].", ["code/orders.py:2-2"], read_ledger())
    assert result.ok
    assert result.errors == ()
    assert result.citations == (Citation("code/orders.py", 2, 2),)
    assert result.source_citations == (Citation("app/orders.py", 2, 2),)


def test_semantic_search_chunk_counts_as_read():
    ledger = Ledger()
    ledger.record_chunk(chunk("code/payments.py", 1, 6, "app/payments.py"))
    assert validate("Refunds [code/payments.py:1-3].", ["code/payments.py:1-3"], ledger).ok


def test_citation_outside_every_read_range_fails_as_not_read():
    result = validate("Filler [code/orders.py:25-30].", ["code/orders.py:25-30"], read_ledger())
    assert not result.ok
    assert "not_read" in result.errors


def test_citation_of_a_grep_hit_only_fails_as_not_read():
    ledger = Ledger()
    ledger.record_seen("code/orders.py", 12, "    # see refund policy in payments")
    result = validate("See refund policy [code/orders.py:12-12].", ["code/orders.py:12-12"], ledger)
    assert not result.ok
    assert "not_read" in result.errors


def test_unmapped_path_fails_even_when_read():
    ledger = Ledger()
    ledger.record_read("notes/unmapped.txt", 1, 3, "unmapped note 1\nunmapped note 2\nunmapped note 3")
    result = validate("A note [notes/unmapped.txt:1-2].", ["notes/unmapped.txt:1-2"], ledger)
    assert not result.ok
    assert "unmapped_path" in result.errors


def test_corpus_only_path_maps_to_itself():
    ledger = Ledger()
    ledger.record_read("docs/architecture.md", 1, 2, "a\nb")
    result = validate("Layout [docs/architecture.md:1-2].", ["docs/architecture.md:1-2"], ledger)
    assert result.ok
    assert result.source_citations == (Citation("docs/architecture.md", 1, 2),)


@pytest.mark.parametrize("answer,citations", [
    ("", ["code/orders.py:2-2"]),                                        # empty answer
    ("Orders cap items at 50.", []),                                     # no citation
    ("Cap [code/orders.py:2].", ["code/orders.py:2"]),                   # no line range
    ("Cap [code/orders.py:5-2].", ["code/orders.py:5-2"]),               # start > end
    ("Cap [code/orders.py:0-2].", ["code/orders.py:0-2"]),               # line 0
    ("Cap [code/orders.py:2-2].", ["code/orders.py:2-2", "code/orders.py:3-3"]),  # listed, not inline
    ("Cap [code/orders.py:2-2] and [code/orders.py:3-3].", ["code/orders.py:2-2"]),  # inline, not listed
])
def test_invalid_format_fails(answer, citations):
    result = validate(answer, citations, read_ledger())
    assert not result.ok
    assert "format" in result.errors
