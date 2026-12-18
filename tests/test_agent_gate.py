"""Human gate (contract section 11): display, hash, approve / refuse / defer, post refusals."""

import dataclasses
import hashlib
import json
from datetime import datetime, timezone

import pytest

from agent_fakes import ORDERS
from cite_and_seek.agent import gate
from cite_and_seek.agent.gate import AnswerRecord, GateError, PostRefused
from cite_and_seek.agent.ledger import Ledger
from cite_and_seek.agent.validator import Citation

NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)


def make_record(origin: str = "demo", answer: str = "Orders over 50 items raise [code/orders.py:5-7].") -> AnswerRecord:
    ledger = Ledger()
    ledger.record_read("code/orders.py", 1, 10, "\n".join(ORDERS[:10]))
    return AnswerRecord(answer_id="A1", origin=origin, question="How are orders validated?", answer=answer,
                        citations=(Citation("code/orders.py", 5, 7),), ledger=ledger.entries(),
                        steps=2, cost_usd=0.0123)


@pytest.fixture
def dirs(tmp_path):
    return {"answers_dir": tmp_path / "answers", "approvals_dir": tmp_path / "approvals"}


def save(record, dirs):
    gate.save_answer(record, dirs["answers_dir"])


def show(corpus, dirs) -> bytes:
    return gate.render_review("A1", answers_dir=dirs["answers_dir"], corpus_root=corpus)


def decide(decision, corpus, dirs, approver="owner"):
    return gate.review("A1", decision, approver, corpus_root=corpus, now=NOW, **dirs)


def post(corpus, dirs, tmp_path):
    return gate.post("A1", corpus_root=corpus, posted_dir=tmp_path / "posted", **dirs)


# Display

def test_review_shows_the_answer_the_real_cited_lines_steps_and_cost(corpus, dirs):
    save(make_record(), dirs)
    text = show(corpus, dirs).decode("utf-8")
    assert "Orders over 50 items raise [code/orders.py:5-7]." in text
    for line in ORDERS[4:7]:
        assert line in text
    assert "Steps: 2" in text
    assert "Cost: $0.0123" in text


def test_review_shows_file_content_not_the_model_text(corpus, dirs):
    save(make_record(answer="The limit is 9999 [code/orders.py:5-7]."), dirs)
    text = show(corpus, dirs).decode("utf-8")
    assert "    if len(items) > MAX_ITEMS_PER_ORDER:" in text


def test_review_refuses_when_the_cited_file_no_longer_matches_the_ledger_hash(corpus, dirs):
    save(make_record(), dirs)
    path = corpus / "code" / "orders.py"
    path.write_text(path.read_text().replace("MAX_ITEMS_PER_ORDER = 50", "MAX_ITEMS_PER_ORDER = 5"))
    with pytest.raises(GateError):
        show(corpus, dirs)


def test_review_display_is_byte_stable(corpus, dirs):
    save(make_record(), dirs)
    assert show(corpus, dirs) == show(corpus, dirs)


# Approval record

@pytest.mark.parametrize("decision", ["approve", "refuse", "defer"])
def test_each_decision_writes_an_approval_record_with_the_hash_of_the_displayed_bytes(corpus, dirs, decision):
    save(make_record(), dirs)
    record = decide(decision, corpus, dirs)
    assert (record.answer_id, record.approver, record.decision) == ("A1", "owner", decision)
    assert record.decided_at == "2026-12-18T12:00:00Z"
    assert record.sha256 == hashlib.sha256(show(corpus, dirs)).hexdigest()
    stored = [json.loads(p.read_text()) for p in dirs["approvals_dir"].iterdir()]
    assert any(s["decision"] == decision and s["sha256"] == record.sha256 for s in stored)


def test_unknown_decision_is_rejected(corpus, dirs):
    save(make_record(), dirs)
    with pytest.raises(ValueError):
        decide("maybe", corpus, dirs)


# Post

def test_approved_answer_posts_with_a_simulated_post_header(corpus, dirs, tmp_path):
    save(make_record(), dirs)
    decide("approve", corpus, dirs)
    posted = post(corpus, dirs, tmp_path)
    assert posted.parent == tmp_path / "posted"
    content = posted.read_text()
    assert "SIMULATED POST" in content.splitlines()[0]
    assert "Orders over 50 items raise [code/orders.py:5-7]." in content


def test_post_without_any_approval_record_is_refused(corpus, dirs, tmp_path):
    save(make_record(), dirs)
    with pytest.raises(PostRefused):
        post(corpus, dirs, tmp_path)
    assert not (tmp_path / "posted").exists() or not any((tmp_path / "posted").iterdir())


@pytest.mark.parametrize("decision", ["refuse", "defer"])
def test_post_after_refuse_or_defer_is_refused(corpus, dirs, tmp_path, decision):
    save(make_record(), dirs)
    decide(decision, corpus, dirs)
    with pytest.raises(PostRefused):
        post(corpus, dirs, tmp_path)


def test_post_is_refused_when_the_hash_no_longer_matches(corpus, dirs, tmp_path):
    save(make_record(), dirs)
    decide("approve", corpus, dirs)
    save(dataclasses.replace(make_record(), steps=3), dirs)
    with pytest.raises(PostRefused):
        post(corpus, dirs, tmp_path)


def test_evaluation_answers_never_post_even_when_approved(corpus, dirs, tmp_path):
    save(make_record(origin="eval"), dirs)
    decide("approve", corpus, dirs)
    with pytest.raises(PostRefused):
        post(corpus, dirs, tmp_path)
