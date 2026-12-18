"""Smoke tests: one per agent CLI command, through cite_and_seek.cli.main. Scripted fake model, fake
retriever, test-only fixture corpus; no network, no golden data."""

import json
import re
import sys

import pytest

from agent_fakes import ScriptedModel, call
from cite_and_seek import cli
from cite_and_seek.agent import cli as agent_cli

GOOD = [call("read_file", path="code/orders.py", start=1, end=10),
        call("propose_answer", answer="Orders over 50 items raise [code/orders.py:5-7].",
             citations=["code/orders.py:5-7"])]


@pytest.fixture
def agent_env(corpus, retriever, tmp_path, monkeypatch):
    """Point the agent CLI at the fixture corpus and temporary folders; script the model."""
    model = ScriptedModel([])
    for name, path in (("CORPUS_ROOT", corpus), ("ANSWERS_DIR", tmp_path / "answers"),
                       ("APPROVALS_DIR", tmp_path / "approvals"), ("POSTED_DIR", tmp_path / "posted"),
                       ("DEV_TRACES_DIR", tmp_path / "dev_traces"),
                       ("REPORTS_TRACES_DIR", tmp_path / "reports_traces"),
                       ("DEV_QUERIES", tmp_path / "dev_queries.txt")):
        monkeypatch.setattr(agent_cli, name, path)
    (tmp_path / "dev_queries.txt").write_text("What does create_order check?\n\nHow are refunds handled?\n")
    monkeypatch.setattr(agent_cli, "make_model", lambda: model)
    monkeypatch.setattr(agent_cli, "make_retriever", lambda corpus_root: retriever)
    return model


def main(monkeypatch, *argv: str) -> None:
    monkeypatch.setattr(sys, "argv", ["cite-and-seek", *argv])
    cli.main()


def asked_answer_id(agent_env, monkeypatch, capsys) -> str:
    agent_env.script = list(GOOD)
    main(monkeypatch, "agent", "ask", "--question", "How are orders validated?")
    return re.search(r"Answer ID: (\S+)", capsys.readouterr().out).group(1)


def test_agent_ask_question_answers_and_saves_for_review(agent_env, monkeypatch, capsys, tmp_path):
    agent_env.script = list(GOOD)
    main(monkeypatch, "agent", "ask", "--question", "How are orders validated?")
    out = capsys.readouterr().out
    answer_id = re.search(r"Answer ID: (\S+)", out).group(1)
    assert "State: answered" in out
    assert "app/orders.py:5-7" in out
    assert json.loads((tmp_path / "answers" / f"{answer_id}.json").read_text())["origin"] == "demo"


# Trace routing: free text never reaches the readable dev folder (contract section 10)

def test_free_text_question_traces_to_reports_never_to_dev(agent_env, monkeypatch, capsys, tmp_path):
    agent_env.script = list(GOOD)
    main(monkeypatch, "agent", "ask", "--question", "How are orders validated?")
    answer_id = re.search(r"Answer ID: (\S+)", capsys.readouterr().out).group(1)
    assert (tmp_path / "reports_traces" / answer_id / "trace.jsonl").is_file()
    assert not (tmp_path / "dev_traces").exists()


def test_dev_query_by_number_traces_to_dev(agent_env, monkeypatch, capsys, tmp_path):
    agent_env.script = [call("abstain", reason="no evidence")]
    main(monkeypatch, "agent", "ask", "--dev", "2")
    answer_id = re.search(r"Answer ID: (\S+)", capsys.readouterr().out).group(1)
    assert "How are refunds handled?" in agent_env.requests[0].input[0]["content"]  # 2nd non-blank line
    assert (tmp_path / "dev_traces" / answer_id / "trace.jsonl").is_file()
    assert not (tmp_path / "reports_traces").exists()


def test_dev_query_number_out_of_range_is_refused(agent_env, monkeypatch):
    with pytest.raises(SystemExit, match="--dev must be between 1 and 2"):
        main(monkeypatch, "agent", "ask", "--dev", "3")
    assert agent_env.requests == []


def test_agent_ask_incident_excludes_its_own_copy(agent_env, monkeypatch, capsys, corpus, tmp_path):
    (corpus / "incidents" / "SCN-02.md").write_text(
        "scenario: Checkout slow\nhypothetical_situation: >\n  Orders time out at peak.\nlabel: performance\n")
    agent_env.script = [call("read_file", path="incidents/SCN-02.md", start=1, end=3),
                        call("abstain", reason="no evidence")]
    main(monkeypatch, "agent", "ask", "--incident", "SCN-02")
    out = capsys.readouterr().out
    answer_id = re.search(r"Answer ID: (\S+)", out).group(1)
    assert "State: abstained" in out
    assert "Checkout slow" in agent_env.requests[0].input[0]["content"]
    first = json.loads((tmp_path / "dev_traces" / answer_id / "trace.jsonl").read_text().splitlines()[0])
    assert first["policy_decision"]["allowed"] is False  # trace routed to dev/traces/
    assert not (tmp_path / "reports_traces").exists()


def test_agent_gate_review_records_the_decision(agent_env, monkeypatch, capsys, tmp_path):
    answer_id = asked_answer_id(agent_env, monkeypatch, capsys)
    monkeypatch.setattr("builtins.input", lambda prompt: "approve")
    main(monkeypatch, "agent", "gate", "review", answer_id, "--approver", "owner")
    out = capsys.readouterr().out
    assert "    if len(items) > MAX_ITEMS_PER_ORDER:" in out
    assert "Recorded approve by owner" in out
    records = [json.loads(p.read_text()) for p in (tmp_path / "approvals").iterdir()]
    assert [(r["answer_id"], r["decision"]) for r in records] == [(answer_id, "approve")]


def test_agent_post_writes_a_simulated_post_only_after_approval(agent_env, monkeypatch, capsys, tmp_path):
    answer_id = asked_answer_id(agent_env, monkeypatch, capsys)
    with pytest.raises(SystemExit, match="post refused: no approval record"):
        main(monkeypatch, "agent", "post", answer_id)
    monkeypatch.setattr("builtins.input", lambda prompt: "approve")
    main(monkeypatch, "agent", "gate", "review", answer_id, "--approver", "owner")
    main(monkeypatch, "agent", "post", answer_id)
    assert "SIMULATED POST written to" in capsys.readouterr().out
    posted = (tmp_path / "posted" / f"{answer_id}.txt").read_text()
    assert posted.splitlines()[0].startswith("SIMULATED POST")
