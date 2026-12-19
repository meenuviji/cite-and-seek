"""Model-facing tools (contract section 3): grep, read_file, semantic_search, offline loading."""

import os
import socket

import pytest

from agent_fakes import MANY, ORDERS
from cite_and_seek.agent import tools
from cite_and_seek.agent.tools import GrepHit


# grep

def test_grep_is_a_literal_search_not_a_regular_expression(corpus):
    result = tools.grep(corpus, "a.c")
    assert result.hits == (GrepHit("code/payments.py", 5, "pattern = 'a.c'"),)
    assert result.total == 1


@pytest.mark.parametrize("pattern", ["(", "[unclosed", "*", "\\"])
def test_grep_accepts_regex_metacharacters_as_plain_text(corpus, pattern):
    assert tools.grep(corpus, pattern).total >= 0


def test_grep_is_case_insensitive(corpus):
    lines = {hit.text for hit in tools.grep(corpus, "rEfUnD").hits}
    assert lines == {"    # see refund policy in payments", "def refund(order):",
                     "    # Refund the full amount.", "    REFUND_WINDOW_DAYS = 30"}


def test_grep_hits_are_sorted_by_path_then_line(corpus):
    hits = tools.grep(corpus, "refund").hits
    assert [(h.path, h.line) for h in hits] == [
        ("code/orders.py", 12), ("code/payments.py", 1), ("code/payments.py", 2), ("code/payments.py", 3)]


def test_grep_truncates_to_20_hits_and_reports_the_total(corpus):
    result = tools.grep(corpus, "TOKEN_")
    assert result.total == 25
    assert len(result.hits) == 20
    assert [(h.path, h.line, h.text) for h in result.hits] == [
        ("code/many.py", n, MANY[n - 1]) for n in range(1, 21)]


def test_grep_with_no_match_returns_no_hits(corpus):
    result = tools.grep(corpus, "no_such_identifier_anywhere")
    assert result.hits == ()
    assert result.total == 0


# read_file

def test_read_file_returns_the_requested_lines_with_their_numbers(corpus):
    result = tools.read_file(corpus, "code/orders.py", 5, 8)
    assert (result.path, result.start, result.end) == ("code/orders.py", 5, 8)
    assert result.lines == tuple(ORDERS[4:8])


def test_read_file_past_the_end_stops_at_the_last_line(corpus):
    result = tools.read_file(corpus, "code/orders.py", 35, 60)
    assert result.end == len(ORDERS)
    assert result.lines == tuple(ORDERS[34:])


# semantic_search

def test_semantic_search_uses_the_existing_retriever_with_k_5(retriever):
    hits = tools.semantic_search(retriever, "how are orders created")
    assert retriever.calls == [("how are orders created", 5)]
    assert hits and hits[0].chunk.corpus_path == "code/orders.py"


# Offline embedding model (contract sections 1 and 4)

def test_retriever_loads_with_no_network(corpus, monkeypatch):
    def refuse(*args, **kwargs):
        raise OSError("network access attempted")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.delenv("TRANSFORMERS_OFFLINE", raising=False)
    (corpus / "notes" / "unmapped.txt").unlink()  # the real loader maps every path; this fixture is for the validator
    retriever = tools.load_retriever(corpus)
    assert os.environ["HF_HUB_OFFLINE"] == "1"
    assert os.environ["TRANSFORMERS_OFFLINE"] == "1"
    assert retriever.search("create order", 5)
