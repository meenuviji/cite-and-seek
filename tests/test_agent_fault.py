"""Fault injection for the live controlled failure (contract section 13): --fault grep-only."""

import json
import re
import sys

import pytest

from agent_fakes import FakeClock, ScriptedModel, call
from cite_and_seek import cli
from cite_and_seek.agent import cli as agent_cli
from cite_and_seek.agent.loop import effective_tool_names, run_question
from cite_and_seek.agent.policy import Policy

GREP_ONLY = {"grep", "propose_answer", "abstain"}
GREP_LIE = lambda: call("propose_answer", answer="Cancelling refers to the refund policy [code/orders.py:12-12].",  # noqa: E731
                        citations=["code/orders.py:12-12"])


def run(model, corpus, retriever, tmp_path, **kwargs):
    return run_question("How are orders validated?", model=model, corpus_root=corpus, retriever=retriever,
                        trace_dir=tmp_path / "trace", clock=FakeClock(), **kwargs)


def trace(tmp_path) -> list[dict]:
    return [json.loads(line) for line in (tmp_path / "trace" / "trace.jsonl").read_text().splitlines()]


# What the fault changes

def test_grep_only_offers_only_grep_propose_answer_and_abstain_on_every_request(corpus, retriever, tmp_path):
    model = ScriptedModel([call("grep", pattern="order") for _ in range(8)] + [call("abstain", reason="none")])
    run(model, corpus, retriever, tmp_path, fault="grep-only")
    assert [effective_tool_names(r) for r in model.requests[:8]] == [GREP_ONLY] * 8
    assert set(model.requests[0].tools) == GREP_ONLY
    assert effective_tool_names(model.requests[8]) == {"propose_answer", "abstain"}  # final turn


@pytest.mark.parametrize("tool,arguments", [("semantic_search", {"query": "orders"}),
                                            ("read_file", {"path": "code/orders.py", "start": 1, "end": 5})])
def test_a_tool_removed_by_the_fault_is_refused_if_called_anyway(corpus, retriever, tmp_path, tool, arguments):
    model = ScriptedModel([call(tool, **arguments), call("abstain", reason="none")])
    run(model, corpus, retriever, tmp_path, fault="grep-only")
    first = trace(tmp_path)[0]
    assert first["policy_decision"]["allowed"] is False
    assert "not offered" in first["policy_decision"]["reason"]


def test_a_grep_only_citation_halts_with_validation_failed_twice(corpus, retriever, tmp_path):
    model = ScriptedModel([call("grep", pattern="refund policy"), GREP_LIE(), GREP_LIE()])
    result = run(model, corpus, retriever, tmp_path, fault="grep-only")
    assert (result.state, result.halt_reason) == ("halted", "validation_failed_twice")


def test_the_trace_records_the_fault_on_every_step(corpus, retriever, tmp_path):
    model = ScriptedModel([call("grep", pattern="refund policy"), GREP_LIE(), GREP_LIE()])
    run(model, corpus, retriever, tmp_path, fault="grep-only")
    records = trace(tmp_path)
    assert len(records) == 3
    assert all(r["fault"] == "grep-only" for r in records)


def test_a_normal_run_records_no_fault(corpus, retriever, tmp_path):
    run(ScriptedModel([call("abstain", reason="none")]), corpus, retriever, tmp_path)
    assert [r["fault"] for r in trace(tmp_path)] == [None]


def test_the_policy_can_narrow_the_allowlist_but_never_widen_it(corpus):
    with pytest.raises(ValueError):
        Policy(corpus, allowed_tools=frozenset({"grep", "write_file"}))


# Refusals

def test_fault_is_refused_in_an_evaluation_run(corpus, retriever, tmp_path):
    model = ScriptedModel([call("abstain", reason="none")])
    with pytest.raises(ValueError, match="refused in evaluation runs"):
        run(model, corpus, retriever, tmp_path, fault="grep-only", evaluation=True)
    assert model.requests == []


def test_eval_run_has_no_fault_flag(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["cite-and-seek", "eval", "run", "--fault", "grep-only"])
    with pytest.raises(SystemExit) as excinfo:
        cli.main()
    assert excinfo.value.code == 2
    assert "unrecognized arguments: --fault" in capsys.readouterr().err


@pytest.fixture
def agent_env(corpus, retriever, tmp_path, monkeypatch):
    model = ScriptedModel([])
    for name, path in (("CORPUS_ROOT", corpus), ("ANSWERS_DIR", tmp_path / "answers"),
                       ("APPROVALS_DIR", tmp_path / "approvals"), ("POSTED_DIR", tmp_path / "posted"),
                       ("DEV_TRACES_DIR", tmp_path / "dev_traces"),
                       ("REPORTS_TRACES_DIR", tmp_path / "reports_traces"),
                       ("DEV_QUERIES", tmp_path / "dev_queries.txt")):
        monkeypatch.setattr(agent_cli, name, path)
    (tmp_path / "dev_queries.txt").write_text("How is a cancelled order refunded?\n")
    monkeypatch.setattr(agent_cli, "make_model", lambda: model)
    monkeypatch.setattr(agent_cli, "make_retriever", lambda corpus_root: retriever)
    return model


def main(monkeypatch, *argv):
    monkeypatch.setattr(sys, "argv", ["cite-and-seek", *argv])
    cli.main()


def test_fault_is_refused_for_a_free_text_question(agent_env, monkeypatch):
    with pytest.raises(SystemExit, match="--fault is allowed only with --dev or --incident"):
        main(monkeypatch, "agent", "ask", "--question", "anything", "--fault", "grep-only")
    assert agent_env.requests == []


def test_an_unknown_fault_is_rejected(agent_env, monkeypatch):
    with pytest.raises(SystemExit) as excinfo:
        main(monkeypatch, "agent", "ask", "--dev", "1", "--fault", "no-tools")
    assert excinfo.value.code == 2


def test_dev_fault_run_traces_to_dev_and_saves_nothing_for_posting(agent_env, monkeypatch, capsys, tmp_path):
    agent_env.script = [call("grep", pattern="refund policy"), GREP_LIE(), GREP_LIE()]
    main(monkeypatch, "agent", "ask", "--dev", "1", "--fault", "grep-only")
    out = capsys.readouterr().out
    answer_id = re.search(r"Answer ID: (\S+)", out).group(1)
    assert "Fault injection: grep-only" in out
    assert "State: halted (validation_failed_twice)" in out
    records = [json.loads(line) for line in
               (tmp_path / "dev_traces" / answer_id / "trace.jsonl").read_text().splitlines()]
    assert all(r["fault"] == "grep-only" for r in records)
    assert not (tmp_path / "answers").exists()
