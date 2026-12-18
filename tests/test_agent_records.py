"""Evaluation records on RunResult (decision 26, plan step 1): the model ID each response reported
(decision 21), token totals, tool-call counts, refusals, and the files read_file and grep touched.
None of them changes how a run proceeds."""

import json

import httpx
import openai

from agent_fakes import FakeClock, ScriptedModel, call
from cite_and_seek.agent.loop import AgentRequest, ModelAPIError, OpenAIAgentModel, run_question
from cite_and_seek.generation import OPENAI_MODEL_ID

READ = lambda: call("read_file", path="code/orders.py", start=1, end=10)  # noqa: E731
GOOD = lambda: call("propose_answer", answer="Orders over 50 items raise [code/orders.py:5-7].",  # noqa: E731
                    citations=["code/orders.py:5-7"])


def run(model, corpus, retriever, tmp_path):
    return run_question("How are orders validated?", model=model, corpus_root=corpus, retriever=retriever,
                        trace_dir=tmp_path / "trace", clock=FakeClock())


def test_run_records_the_reported_model_and_token_totals(corpus, retriever, tmp_path):
    model = ScriptedModel([READ(), GOOD()], input_tokens=1000, output_tokens=50, model="snap-1")
    result = run(model, corpus, retriever, tmp_path)
    assert result.response_models == ("snap-1",)
    assert (result.input_tokens, result.output_tokens) == (2000, 100)
    assert (result.cached_input_tokens, result.reasoning_tokens) == (0, 0)


def test_no_reported_model_gives_an_empty_tuple(corpus, retriever, tmp_path):
    assert run(ScriptedModel([READ(), GOOD()]), corpus, retriever, tmp_path).response_models == ()


def test_tool_calls_count_every_call_by_name_refused_and_terminal_included(corpus, retriever, tmp_path):
    model = ScriptedModel([call("grep", pattern="order"), READ(), call("write_file", path="x", text="y"), GOOD()])
    result = run(model, corpus, retriever, tmp_path)
    assert result.state == "answered"
    assert result.tool_calls == {"grep": 1, "read_file": 1, "write_file": 1, "propose_answer": 1}
    assert result.refusals == 1
    assert sum(result.tool_calls.values()) == result.steps


def test_files_read_and_grep_hits_are_recorded_by_corpus_path(corpus, retriever, tmp_path):
    model = ScriptedModel([call("semantic_search", query="refunds"), call("grep", pattern="refund"),
                           READ(), GOOD()])
    result = run(model, corpus, retriever, tmp_path)
    # semantic_search chunks are read for the ledger, but are not read_file calls.
    assert result.files_read == ("code/orders.py",)
    assert result.files_grep_hit == ("code/orders.py", "code/payments.py")


def test_search_chunks_are_recorded_apart_from_read_file(corpus, retriever, tmp_path):
    # The answer cites a search chunk, never read with read_file: the record must not credit read_file.
    model = ScriptedModel([call("semantic_search", query="order validation"), GOOD()])
    result = run(model, corpus, retriever, tmp_path)
    assert result.state == "answered"
    assert result.files_search_hit == ("code/orders.py", "code/payments.py")
    assert (result.files_read, result.files_grep_hit) == ((), ())


def test_read_file_alone_records_no_search_hit(corpus, retriever, tmp_path):
    result = run(ScriptedModel([READ(), GOOD()]), corpus, retriever, tmp_path)
    assert (result.files_read, result.files_search_hit) == (("code/orders.py",), ())


def test_each_failed_validation_records_its_verdict_codes(corpus, retriever, tmp_path):
    unread = call("propose_answer", answer="Cancel sets a flag [code/orders.py:11-13].",
                  citations=["code/orders.py:11-13"])
    passed = run(ScriptedModel([READ(), unread, GOOD()]), corpus, retriever, tmp_path)
    assert (passed.state, passed.validation_errors) == ("answered", (("not_read",),))
    unread2 = call("propose_answer", answer="Cancel sets a flag [code/orders.py:11-13].",
                   citations=["code/orders.py:11-13"])
    badform = call("propose_answer", answer="No citation here.", citations=[])
    halted = run(ScriptedModel([READ(), unread2, badform]), corpus, retriever, tmp_path / "second")
    assert (halted.halt_reason, halted.validation_errors) == ("validation_failed_twice", (("not_read",), ("format",)))
    assert run(ScriptedModel([READ(), GOOD()]), corpus, retriever, tmp_path / "third").validation_errors == ()


def test_a_refused_read_file_records_no_file(corpus, retriever, tmp_path):
    model = ScriptedModel([call("read_file", path="../.env", start=1, end=5), call("abstain", reason="none")])
    result = run(model, corpus, retriever, tmp_path)
    assert result.files_read == ()
    assert result.refusals == 1


def test_a_halted_run_keeps_its_records(corpus, retriever, tmp_path):
    model = ScriptedModel([READ(), ModelAPIError("bad request", status=400)], model="snap-1")
    result = run(model, corpus, retriever, tmp_path)
    assert (result.state, result.halt_reason) == ("halted", "api_error")
    assert result.response_models == ("snap-1",)
    assert result.tool_calls == {"read_file": 1}
    assert result.files_read == ("code/orders.py",)


def test_openai_adapter_reports_the_response_model_and_reasoning_tokens():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "id": "resp_m", "object": "response", "created_at": 0, "model": OPENAI_MODEL_ID,
            "status": "completed", "parallel_tool_calls": False, "tool_choice": "required", "tools": [],
            "output": [{"type": "function_call", "id": "fc_1", "call_id": "call_1", "name": "abstain",
                        "arguments": json.dumps({"reason": "none"}), "status": "completed"}],
            "usage": {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110,
                      "input_tokens_details": {"cached_tokens": 20},
                      "output_tokens_details": {"reasoning_tokens": 3}}})

    client = openai.OpenAI(api_key="test", base_url="http://test/v1", max_retries=0,
                           http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    request = AgentRequest(instructions="rules", input=[{"role": "user", "content": "q"}],
                           tools=("abstain",), tool_choice="required", parallel_tool_calls=False)
    turn = OpenAIAgentModel(client).respond(request, timeout_s=10.0)
    assert turn.model == OPENAI_MODEL_ID
    assert (turn.cached_input_tokens, turn.reasoning_tokens) == (20, 3)
