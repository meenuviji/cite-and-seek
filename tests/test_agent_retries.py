"""Model-call retries (contract section 5): max_retries=0 on the client, the agent's own bounded retry
for 429, 5xx, and connection errors, at most 2 retries with 1 s and 2 s backoff, each attempt given only the time left."""

import httpx
import openai
import pytest

from agent_fakes import FakeClock, FakeSleep, ScriptedModel, call
from cite_and_seek.agent.loop import (AgentRequest, ModelAPIError, ModelTimeout, OpenAIAgentModel, is_transient,
                                      run_question)

ABSTAIN = lambda: call("abstain", reason="none")  # noqa: E731


def run(model, corpus, retriever, tmp_path, clock):
    sleep = FakeSleep(clock)
    result = run_question("q", model=model, corpus_root=corpus, retriever=retriever, trace_dir=tmp_path / "t",
                          clock=clock, sleep=sleep)
    return result, sleep


# Classification

@pytest.mark.parametrize("status", [429, 500, 502, 503, 504, None])
def test_429_5xx_and_connection_errors_are_transient(status):
    assert is_transient(ModelAPIError("x", status=status))


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422])
def test_other_errors_are_not_transient(status):
    assert not is_transient(ModelAPIError("x", status=status))


# The loop's bounded retry

@pytest.mark.parametrize("status", [429, 503, None])
def test_one_transient_error_is_retried_after_a_1_second_backoff(corpus, retriever, tmp_path, status):
    clock = FakeClock()
    model = ScriptedModel([ModelAPIError("x", status=status), ABSTAIN()], clock=clock, seconds_per_call=10.0)
    result, sleep = run(model, corpus, retriever, tmp_path, clock)
    assert result.state == "abstained"
    assert sleep.calls == [1.0]
    assert model.timeouts == pytest.approx([120.0, 109.0])  # 120 - 10 s first attempt - 1 s backoff


def test_two_transient_errors_are_retried_with_1_and_2_second_backoff(corpus, retriever, tmp_path):
    clock = FakeClock()
    model = ScriptedModel([ModelAPIError("x", status=429), ModelAPIError("connection refused"), ABSTAIN()],
                          clock=clock, seconds_per_call=10.0)
    result, sleep = run(model, corpus, retriever, tmp_path, clock)
    assert result.state == "abstained"
    assert sleep.calls == [1.0, 2.0]
    assert model.timeouts == pytest.approx([120.0, 109.0, 97.0])


@pytest.mark.parametrize("status", [503, None])
def test_third_transient_error_halts_with_api_error(corpus, retriever, tmp_path, status):
    clock = FakeClock()
    model = ScriptedModel([ModelAPIError("x", status=status) for _ in range(3)] + [ABSTAIN()], clock=clock)
    result, sleep = run(model, corpus, retriever, tmp_path, clock)
    assert (result.state, result.halt_reason) == ("halted", "api_error")
    assert len(model.requests) == 3
    assert sleep.calls == [1.0, 2.0]


@pytest.mark.parametrize("status", [400, 401])
def test_non_transient_error_halts_with_api_error_without_retry(corpus, retriever, tmp_path, status):
    clock = FakeClock()
    model = ScriptedModel([ModelAPIError("x", status=status), ABSTAIN()], clock=clock)
    result, sleep = run(model, corpus, retriever, tmp_path, clock)
    assert (result.state, result.halt_reason) == ("halted", "api_error")
    assert len(model.requests) == 1
    assert sleep.calls == []


@pytest.mark.parametrize("status", [429, None])
def test_no_retry_when_no_time_would_be_left_after_the_backoff(corpus, retriever, tmp_path, status):
    clock = FakeClock()
    model = ScriptedModel([ModelAPIError("x", status=status), ABSTAIN()], clock=clock, seconds_per_call=119.5)
    result, sleep = run(model, corpus, retriever, tmp_path, clock)
    assert (result.state, result.halt_reason) == ("halted", "api_error")
    assert len(model.requests) == 1


def test_retries_reset_for_each_model_call(corpus, retriever, tmp_path):
    clock = FakeClock()
    model = ScriptedModel([ModelAPIError("x", status=429), ModelAPIError("x", status=429),
                           call("grep", pattern="order"),
                           ModelAPIError("x", status=429), ModelAPIError("x", status=429), ABSTAIN()], clock=clock)
    result, sleep = run(model, corpus, retriever, tmp_path, clock)
    assert result.state == "abstained"
    assert sleep.calls == [1.0, 2.0, 1.0, 2.0]


def test_request_timeout_halts_with_wallclock(corpus, retriever, tmp_path):
    clock = FakeClock()
    model = ScriptedModel([ModelTimeout("request timed out"), ABSTAIN()], clock=clock)
    result, sleep = run(model, corpus, retriever, tmp_path, clock)
    assert (result.state, result.halt_reason) == ("halted", "wallclock")
    assert len(model.requests) == 1


# The OpenAI adapter

def adapter(status: int | None = None, exc: Exception | None = None) -> OpenAIAgentModel:
    def handler(request: httpx.Request) -> httpx.Response:
        if exc is not None:
            raise exc
        return httpx.Response(status, json={"error": {"message": "x", "type": "x", "code": None}})
    client = openai.OpenAI(api_key="test", base_url="http://test/v1", max_retries=0,
                           http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    return OpenAIAgentModel(client)


REQUEST = AgentRequest(instructions="rules", input=[{"role": "user", "content": "q"}], tools=("abstain",),
                       tool_choice="required", parallel_tool_calls=False)


def test_default_client_has_sdk_retries_disabled(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    assert OpenAIAgentModel().client.max_retries == 0


@pytest.mark.parametrize("status", [400, 429, 500, 503])
def test_adapter_raises_model_api_error_with_the_http_status(status):
    with pytest.raises(ModelAPIError) as excinfo:
        adapter(status=status).respond(REQUEST, timeout_s=30.0)
    assert excinfo.value.status == status


def test_adapter_raises_model_api_error_without_status_on_a_connection_error():
    with pytest.raises(ModelAPIError) as excinfo:
        adapter(exc=httpx.ConnectError("refused")).respond(REQUEST, timeout_s=30.0)
    assert excinfo.value.status is None


def test_adapter_raises_model_timeout_when_the_request_times_out():
    with pytest.raises(ModelTimeout):
        adapter(exc=httpx.ReadTimeout("timed out")).respond(REQUEST, timeout_s=30.0)
