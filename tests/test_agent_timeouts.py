"""Per-tool timeouts (contract section 5): cooperative deadline checks, no thread or signal interruption."""

import json

import httpx
import openai
import pytest

from agent_fakes import FakeClock, ScriptedModel, TickingClock, call
from cite_and_seek.agent import tools
from cite_and_seek.agent.loop import AgentRequest, OpenAIAgentModel, run_question
from cite_and_seek.agent.tools import ToolTimeout
from cite_and_seek.generation import OPENAI_MODEL_ID


# grep checks the clock between files

def test_grep_stops_between_files_once_the_deadline_passes(corpus):
    clock = TickingClock(start=0.0, step=1.0)  # the fixture corpus holds 7 files
    with pytest.raises(ToolTimeout):
        tools.grep(corpus, "order", deadline=2.5, clock=clock)
    assert clock.now < 7.0, "grep kept reading files after the deadline"


def test_grep_already_past_its_deadline_reads_no_file(corpus):
    with pytest.raises(ToolTimeout):
        tools.grep(corpus, "order", deadline=5.0, clock=TickingClock(start=10.0, step=0.0))


def test_grep_within_its_deadline_returns_every_hit(corpus):
    result = tools.grep(corpus, "refund", deadline=1e9, clock=TickingClock(step=1.0))
    assert result.total == 4


# semantic_search and read_file check the clock before they start

def test_read_file_past_its_deadline_is_not_started(corpus):
    with pytest.raises(ToolTimeout):
        tools.read_file(corpus, "code/orders.py", 1, 5, deadline=5.0, clock=lambda: 10.0)


def test_read_file_within_its_deadline_returns_lines(corpus):
    assert tools.read_file(corpus, "code/orders.py", 1, 2, deadline=20.0, clock=lambda: 10.0).end == 2


def test_semantic_search_past_its_deadline_never_calls_the_retriever(retriever):
    with pytest.raises(ToolTimeout):
        tools.semantic_search(retriever, "orders", deadline=5.0, clock=lambda: 10.0)
    assert retriever.calls == []


def test_semantic_search_within_its_deadline_calls_the_retriever(retriever):
    tools.semantic_search(retriever, "orders", deadline=20.0, clock=lambda: 10.0)
    assert retriever.calls == [("orders", 5)]


# The loop: deadlines come from the question's 120 s

def test_model_call_timeout_is_the_time_left_in_the_question(corpus, retriever, tmp_path):
    clock = FakeClock()
    model = ScriptedModel([call("grep", pattern="order"), call("abstain", reason="none")],
                          clock=clock, seconds_per_call=30.0)
    run_question("q", model=model, corpus_root=corpus, retriever=retriever, trace_dir=tmp_path / "t",
                 clock=clock)
    assert model.timeouts == pytest.approx([120.0, 90.0])


def test_a_tool_timeout_halts_the_run_with_wallclock(corpus, retriever, tmp_path, monkeypatch):
    """The loop calls the tools through the tools module, so a ToolTimeout from any tool reaches it."""
    def timed_out(*args, **kwargs):
        raise ToolTimeout("deadline passed between files")
    monkeypatch.setattr(tools, "grep", timed_out)
    model = ScriptedModel([call("grep", pattern="order")])
    result = run_question("q", model=model, corpus_root=corpus, retriever=retriever, trace_dir=tmp_path / "t",
                          clock=FakeClock())
    assert (result.state, result.halt_reason) == ("halted", "wallclock")


# The model call uses the OpenAI client's request timeout

def test_openai_adapter_passes_timeout_s_as_the_request_timeout():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.extensions.get("timeout"), json.loads(request.content)))
        return httpx.Response(200, json={
            "id": "resp_t", "object": "response", "created_at": 0, "model": OPENAI_MODEL_ID,
            "status": "completed", "parallel_tool_calls": False, "tool_choice": "required", "tools": [],
            "output": [{"type": "function_call", "id": "fc_1", "call_id": "call_1", "name": "abstain",
                        "arguments": json.dumps({"reason": "none"}), "status": "completed"}],
            "usage": {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110,
                      "input_tokens_details": {"cached_tokens": 0},
                      "output_tokens_details": {"reasoning_tokens": 0}}})

    client = openai.OpenAI(api_key="test", base_url="http://test/v1", max_retries=0,
                           http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    request = AgentRequest(instructions="rules", input=[{"role": "user", "content": "q"}],
                           tools=("abstain", "grep", "propose_answer", "read_file", "semantic_search"),
                           tool_choice="required", parallel_tool_calls=False)
    turn = OpenAIAgentModel(client).respond(request, timeout_s=42.0)
    timeout, body = seen[-1]
    assert timeout["read"] == pytest.approx(42.0)
    assert (body["tool_choice"], body["parallel_tool_calls"]) == ("required", False)
    assert turn.tool_call.name == "abstain"
    assert turn.tool_call.arguments == {"reason": "none"}
