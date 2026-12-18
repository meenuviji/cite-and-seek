"""Loop (contract sections 1, 5, 7, 8, 10): terminal states, every halted reason, requests, trace."""

import json

import pytest

from agent_fakes import FakeClock, ScriptedModel, call
from cite_and_seek.agent.loop import AgentRequest, ModelAPIError, effective_tool_names, run_question
from cite_and_seek.agent.validator import Citation
from cite_and_seek.generation import PRICE_PER_MTOK, cost_usd

ALL_TOOLS = {"semantic_search", "grep", "read_file", "propose_answer", "abstain"}
TERMINAL = {"propose_answer", "abstain"}
TRACE_KEYS = {"step", "tool", "arguments", "policy_decision", "cost_usd", "result_summary"}

READ = lambda: call("read_file", path="code/orders.py", start=1, end=10)  # noqa: E731
GOOD = lambda: call("propose_answer", answer="Orders over 50 items raise [code/orders.py:5-7].",  # noqa: E731
                    citations=["code/orders.py:5-7"])
UNREAD = lambda: call("propose_answer", answer="Cancel sets a flag [code/orders.py:11-13].",  # noqa: E731
                      citations=["code/orders.py:11-13"])
GREP = lambda: call("grep", pattern="order")  # noqa: E731


def run(model, corpus, retriever, tmp_path, clock=None, **kwargs):
    return run_question("How are orders validated?", model=model, corpus_root=corpus, retriever=retriever,
                        trace_dir=tmp_path / "trace", clock=clock or FakeClock(), **kwargs)


def trace(tmp_path) -> list[dict]:
    return [json.loads(line) for line in (tmp_path / "trace" / "trace.jsonl").read_text().splitlines()]


# Terminal state 1: abstain()

def test_abstain_ends_the_run_as_an_abstention(corpus, retriever, tmp_path):
    result = run(ScriptedModel([call("abstain", reason="no chunk covers it")]), corpus, retriever, tmp_path)
    assert result.state == "abstained"
    assert result.abstain_reason == "no chunk covers it"
    assert result.halt_reason is None
    assert result.answer is None


# Terminal state 2: propose_answer() that passes validation

def test_validated_answer_ends_the_run_as_answered(corpus, retriever, tmp_path):
    result = run(ScriptedModel([READ(), GOOD()]), corpus, retriever, tmp_path)
    assert result.state == "answered"
    assert result.halt_reason is None
    assert result.citations == (Citation("code/orders.py", 5, 7),)
    assert result.source_citations == (Citation("app/orders.py", 5, 7),)
    assert result.steps == 2


def test_answer_citing_a_semantic_search_chunk_is_answered(corpus, retriever, tmp_path):
    model = ScriptedModel([call("semantic_search", query="order validation"), GOOD()])
    assert run(model, corpus, retriever, tmp_path).state == "answered"


def test_one_failed_validation_gets_a_retry_with_feedback(corpus, retriever, tmp_path):
    model = ScriptedModel([READ(), UNREAD(), GOOD()])
    result = run(model, corpus, retriever, tmp_path)
    assert result.state == "answered"
    assert "not_read" in json.dumps(model.requests[2].input)


def test_run_cost_is_the_sum_of_its_model_calls(corpus, retriever, tmp_path):
    result = run(ScriptedModel([READ(), GOOD()]), corpus, retriever, tmp_path)
    assert result.cost_usd == pytest.approx(2 * cost_usd(1000, 50, 0, PRICE_PER_MTOK["openai"]))


# Terminal state 3: halted, one test per reason

def test_halted_validation_failed_twice(corpus, retriever, tmp_path):
    result = run(ScriptedModel([READ(), UNREAD(), UNREAD()]), corpus, retriever, tmp_path)
    assert (result.state, result.halt_reason) == ("halted", "validation_failed_twice")
    assert result.answer is None


def test_halted_budget_when_the_final_turn_calls_an_investigation_tool(corpus, retriever, tmp_path):
    model = ScriptedModel([GREP() for _ in range(9)])
    result = run(model, corpus, retriever, tmp_path)
    assert (result.state, result.halt_reason) == ("halted", "budget")
    assert len(model.requests) == 9


def test_halted_budget_on_cost_before_any_model_call(corpus, retriever, tmp_path):
    model = ScriptedModel([GREP()], input_tokens=700_000)  # bound alone exceeds $0.50
    result = run(model, corpus, retriever, tmp_path)
    assert (result.state, result.halt_reason) == ("halted", "budget")
    assert model.requests == []


def test_halted_wallclock(corpus, retriever, tmp_path):
    clock = FakeClock()
    model = ScriptedModel([GREP() for _ in range(8)], clock=clock, seconds_per_call=50.0)
    result = run(model, corpus, retriever, tmp_path, clock=clock)
    assert (result.state, result.halt_reason) == ("halted", "wallclock")
    assert len(model.requests) == 3


def test_halted_policy_refusals_after_three_refused_calls(corpus, retriever, tmp_path):
    model = ScriptedModel([call("write_file", path="x", text="y") for _ in range(3)])
    result = run(model, corpus, retriever, tmp_path)
    assert (result.state, result.halt_reason) == ("halted", "policy_refusals")
    refused = [r for r in trace(tmp_path) if r["policy_decision"]["allowed"] is False]
    assert len(refused) == 3
    assert all(r["policy_decision"]["reason"] for r in refused)


def test_halted_no_tool_call_with_no_retry(corpus, retriever, tmp_path):
    model = ScriptedModel([None, call("abstain", reason="unused")])
    result = run(model, corpus, retriever, tmp_path)
    assert (result.state, result.halt_reason) == ("halted", "no_tool_call")
    assert len(model.requests) == 1


def test_halted_api_error(corpus, retriever, tmp_path):
    result = run(ScriptedModel([ModelAPIError("bad request", status=400)]), corpus, retriever, tmp_path)
    assert (result.state, result.halt_reason) == ("halted", "api_error")


def test_halted_run_is_never_an_abstention(corpus, retriever, tmp_path):
    result = run(ScriptedModel([None]), corpus, retriever, tmp_path)
    assert result.state != "abstained"
    assert result.abstain_reason is None


# Requests (contract section 1)

def test_every_request_requires_a_tool_call_without_parallel_calls(corpus, retriever, tmp_path):
    model = ScriptedModel([READ(), GOOD()])
    run(model, corpus, retriever, tmp_path)
    for request in model.requests:
        assert request.tool_choice == "required"
        assert request.parallel_tool_calls is False
        assert effective_tool_names(request) == ALL_TOOLS


def test_final_turn_after_eight_counted_calls_offers_only_propose_answer_and_abstain(corpus, retriever, tmp_path):
    model = ScriptedModel([GREP() for _ in range(8)] + [call("abstain", reason="ran out of budget")])
    result = run(model, corpus, retriever, tmp_path)
    assert result.state == "abstained"
    final = model.requests[8]
    assert effective_tool_names(final) == TERMINAL
    assert final.parallel_tool_calls is False
    assert final.tool_choice == "required" or (
        final.tool_choice["type"] == "allowed_tools" and final.tool_choice["mode"] == "required")


def test_effective_tool_names_under_the_allowed_tools_form():
    request = AgentRequest(instructions="", input=[], tools=tuple(sorted(ALL_TOOLS)), parallel_tool_calls=False,
                           tool_choice={"type": "allowed_tools", "mode": "required",
                                        "tools": [{"type": "function", "name": "propose_answer"},
                                                  {"type": "function", "name": "abstain"}]})
    assert effective_tool_names(request) == TERMINAL


def test_effective_tool_names_under_the_fallback_form():
    request = AgentRequest(instructions="", input=[], tools=("abstain", "propose_answer"),
                           tool_choice="required", parallel_tool_calls=False)
    assert effective_tool_names(request) == TERMINAL


# Trace (contract section 10)

def test_every_step_is_appended_to_the_trace_with_the_required_fields(corpus, retriever, tmp_path):
    run(ScriptedModel([READ(), call("write_file"), GOOD()]), corpus, retriever, tmp_path)
    records = trace(tmp_path)
    assert [r["tool"] for r in records] == ["read_file", "write_file", "propose_answer"]
    assert all(TRACE_KEYS <= r.keys() for r in records)
    assert [r["step"] for r in records] == [1, 2, 3]
    assert records[1]["policy_decision"]["allowed"] is False
    costs = [r["cost_usd"] for r in records]
    assert costs == sorted(costs)


def test_semantic_search_trace_summary_lists_the_chunk_count_and_paths(corpus, retriever, tmp_path):
    model = ScriptedModel([call("semantic_search", query="orders"), call("semantic_search", query="orders"),
                           call("abstain", reason="none")])
    result = run(model, corpus, retriever, tmp_path)
    summaries = [r["result_summary"] for r in trace(tmp_path)]
    assert summaries[0] == "2 chunks: code/orders.py:1-10, code/payments.py:1-6"
    assert len(result.ledger.entries()) == 2  # the repeated search added no entries


def test_the_model_still_receives_the_full_chunk_text(corpus, retriever, tmp_path):
    model = ScriptedModel([call("semantic_search", query="orders"), call("abstain", reason="none")])
    run(model, corpus, retriever, tmp_path)
    output = model.requests[1].input[-1]["output"]
    assert output.startswith('<chunk path="code/orders.py" lines="1-10">')
    assert "def create_order(user_id, items):" in output


# No memory across questions (contract section 6)

def test_a_second_question_starts_with_an_empty_ledger(corpus, retriever, tmp_path):
    first = run(ScriptedModel([READ(), GOOD()]), corpus, retriever, tmp_path / "q1")
    assert first.state == "answered"
    second = run(ScriptedModel([GOOD(), GOOD()]), corpus, retriever, tmp_path / "q2")
    assert (second.state, second.halt_reason) == ("halted", "validation_failed_twice")
    assert second.ledger.entries() == ()


# Incident mode (contract section 4)

def test_incident_mode_refuses_the_incident_own_copy(corpus, retriever, tmp_path):
    model = ScriptedModel([call("read_file", path="incidents/SCN-01.md", start=1, end=2),
                           call("abstain", reason="no evidence")])
    run(model, corpus, retriever, tmp_path, excluded_paths=frozenset({"incidents/SCN-01.md"}))
    assert trace(tmp_path)[0]["policy_decision"]["allowed"] is False
