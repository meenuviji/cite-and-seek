"""Evidence ledger (contract section 6): read vs seen, content hashes."""

import hashlib

from agent_fakes import chunk
from cite_and_seek.agent.ledger import Ledger


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_read_file_result_is_recorded_as_read_with_its_content_hash():
    entry = Ledger().record_read("code/orders.py", 5, 8, "a\nb\nc\nd")
    assert (entry.corpus_path, entry.start, entry.end, entry.kind) == ("code/orders.py", 5, 8, "read")
    assert entry.sha256 == sha("a\nb\nc\nd")


def test_semantic_search_chunk_is_recorded_as_read_with_its_content_hash():
    c = chunk("code/orders.py", 1, 10, "app/orders.py")
    entry = Ledger().record_chunk(c)
    assert (entry.corpus_path, entry.start, entry.end, entry.kind) == ("code/orders.py", 1, 10, "read")
    assert entry.sha256 == sha(c.text)


def test_grep_hit_is_recorded_as_seen_not_read():
    ledger = Ledger()
    entry = ledger.record_seen("code/orders.py", 12, "    # see refund policy in payments")
    assert (entry.start, entry.end, entry.kind) == (12, 12, "seen")
    assert entry.sha256 == sha("    # see refund policy in payments")
    assert not ledger.is_read("code/orders.py", 12, 12)


def test_entries_keep_every_record_in_order():
    ledger = Ledger()
    ledger.record_seen("code/orders.py", 12, "x")
    ledger.record_read("code/orders.py", 1, 2, "a\nb")
    assert [e.kind for e in ledger.entries()] == ["seen", "read"]


def test_is_read_inside_outside_and_on_another_path():
    ledger = Ledger()
    ledger.record_read("code/orders.py", 5, 10, "\n".join("x" * 6))
    assert ledger.is_read("code/orders.py", 5, 10)
    assert ledger.is_read("code/orders.py", 6, 7)
    assert not ledger.is_read("code/orders.py", 4, 6)
    assert not ledger.is_read("code/orders.py", 10, 11)
    assert not ledger.is_read("code/payments.py", 5, 6)


def test_is_read_across_two_adjacent_read_ranges():
    ledger = Ledger()
    ledger.record_read("code/orders.py", 1, 10, "\n".join("x" * 10))
    ledger.record_read("code/orders.py", 11, 20, "\n".join("y" * 10))
    assert ledger.is_read("code/orders.py", 8, 14)


def test_is_read_with_a_gap_between_read_ranges():
    ledger = Ledger()
    ledger.record_read("code/orders.py", 1, 5, "\n".join("x" * 5))
    ledger.record_read("code/orders.py", 8, 10, "\n".join("y" * 3))
    assert not ledger.is_read("code/orders.py", 4, 9)


def test_a_new_ledger_is_empty():
    assert Ledger().entries() == ()
