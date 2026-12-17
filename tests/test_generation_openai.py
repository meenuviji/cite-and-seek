"""OpenAI generator (decision 21): pinned snapshot, request settings, pre-flight, cost. No live API."""

import json

import httpx
import openai
import pytest

from cite_and_seek.generation import (COST_LIMIT_USD, DEFAULT_GENERATOR, OPENAI_CONTEXT_WINDOW,
                                      OPENAI_MAX_OUTPUT_TOKENS, OPENAI_MODEL_ID, PRICE_PER_MTOK,
                                      CLOSED_BOOK_KNOWLEDGE_SYSTEM_PROMPT, CLOSED_BOOK_SYSTEM_PROMPT,
                                      ClosedBookKnowledgeOpenAIGenerator,
                                      ClosedBookOpenAIGenerator, ContextOverflowError,
                                      CostLimitError, GenerationError, OpenAIGenerator, cost_usd,
                                      estimate_cost_usd, generation_config, make_generator)


def response(text: str, status: str = "completed", reason: str | None = None,
             tokens: tuple[int, int, int] = (100, 20, 0)) -> dict:
    return {"id": "resp_test", "object": "response", "created_at": 0, "model": OPENAI_MODEL_ID,
            "status": status, "incomplete_details": {"reason": reason} if reason else None,
            "output": [{"type": "message", "id": "msg_test", "role": "assistant", "status": "completed",
                        "content": [{"type": "output_text", "text": text, "annotations": []}]}],
            "parallel_tool_calls": False, "tool_choice": "auto", "tools": [],
            "usage": {"input_tokens": tokens[0], "output_tokens": tokens[1], "total_tokens": sum(tokens[:2]),
                      "input_tokens_details": {"cached_tokens": tokens[2]},
                      "output_tokens_details": {"reasoning_tokens": 0}}}


def fake_openai(body: dict | None = None, count: int = 500, sent: list | None = None) -> openai.OpenAI:
    def handler(request: httpx.Request) -> httpx.Response:
        if sent is not None:
            sent.append((request.url.path, json.loads(request.content)))
        if request.url.path.endswith("/responses/input_tokens"):
            return httpx.Response(200, json={"object": "response.input_tokens", "input_tokens": count})
        return httpx.Response(200, json=body)
    return openai.OpenAI(api_key="test", base_url="http://test/v1", max_retries=0,
                         http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_openai_is_the_default_generator():
    assert DEFAULT_GENERATOR == "openai"


def test_request_pins_snapshot_temperature_effort_and_truncation():
    sent = []
    answer = OpenAIGenerator(fake_openai(response("Answer [a.py:1-2]"), sent=sent)).generate("Q?", [])
    _, body = sent[0]
    assert body["model"] == OPENAI_MODEL_ID and OPENAI_MODEL_ID.startswith("gpt-5.4-mini-20")
    assert body["temperature"] == 0.0 and body["reasoning"] == {"effort": "none"}
    assert body["truncation"] == "disabled" and body["store"] is False
    assert body["max_output_tokens"] == OPENAI_MAX_OUTPUT_TOKENS
    assert answer.model == OPENAI_MODEL_ID and not answer.abstained
    assert (answer.input_tokens, answer.output_tokens) == (100, 20)


def test_abstention_detected():
    answer = OpenAIGenerator(fake_openai(response("ABSTAIN: no chunk says."))).generate("Q?", [])
    assert answer.abstained


def test_incomplete_response_raises():
    with pytest.raises(GenerationError, match="max_output_tokens"):
        OpenAIGenerator(fake_openai(response("partial", "incomplete", "max_output_tokens"))).generate("Q?", [])


def test_closed_book_sends_no_chunks():
    sent = []
    ClosedBookOpenAIGenerator(fake_openai(response("ABSTAIN: x"), sent=sent)).generate("Q?", ["ignored"])
    _, body = sent[0]
    assert "<context>" not in body["input"][0]["content"]


def test_knowledge_variant_names_repo_without_abstention_or_citation_rules():
    # Decision 22: the strongest honest closed-book baseline.
    sent = []
    generator = ClosedBookKnowledgeOpenAIGenerator(fake_openai(response("It hashes them."), sent=sent))
    system, user = generator.prompt("Q?", ["ignored"])
    assert system == CLOSED_BOOK_KNOWLEDGE_SYSTEM_PROMPT
    assert "Franklindot04/ecommerce-api" in system
    assert "ABSTAIN" not in system and "Cite" not in system and "cite" not in system
    # Same user message as the abstention variant; only the system prompt differs.
    assert user == ClosedBookOpenAIGenerator.prompt(generator, "Q?", []) [1]
    assert CLOSED_BOOK_SYSTEM_PROMPT != system
    generator.generate("Q?", ["ignored"])
    _, body = sent[0]
    assert "<context>" not in json.dumps(body["input"])


def test_knowledge_variant_only_for_openai():
    with pytest.raises(ValueError):
        make_generator("ollama", knowledge=True)


def test_preflight_counts_with_the_generation_settings():
    sent = []
    counts = OpenAIGenerator(fake_openai(count=500, sent=sent)).preflight([("s", "u"), ("s", "v")])
    assert counts == [500, 500]
    path, body = sent[0]
    assert path.endswith("/responses/input_tokens")
    assert body["model"] == OPENAI_MODEL_ID and body["truncation"] == "disabled"


def test_preflight_refuses_a_prompt_that_does_not_fit():
    too_long = OPENAI_CONTEXT_WINDOW - OPENAI_MAX_OUTPUT_TOKENS + 1
    with pytest.raises(ContextOverflowError):
        OpenAIGenerator(fake_openai(count=too_long)).preflight([("s", "u")])


def test_preflight_refuses_a_run_over_the_cost_limit():
    # Each prompt's upper bound is its input plus a full output allowance.
    per_prompt = estimate_cost_usd([1000])
    n = int(COST_LIMIT_USD / per_prompt) + 1
    with pytest.raises(CostLimitError):
        OpenAIGenerator(fake_openai(count=1000)).preflight([("s", "u")] * n)


def test_cost_bills_cached_input_at_its_rate():
    price = PRICE_PER_MTOK["openai"]
    assert cost_usd(1_000_000, 0, 0, price) == pytest.approx(0.75)
    assert cost_usd(1_000_000, 0, 1_000_000, price) == pytest.approx(0.075)
    assert cost_usd(0, 1_000_000, 0, price) == pytest.approx(4.50)
    # Generators without a cached rate ignore the cached count.
    assert cost_usd(1_000_000, 0, 1_000_000, PRICE_PER_MTOK["haiku"]) == pytest.approx(1.00)


def test_config_records_pinned_settings():
    config = generation_config("openai")
    assert config["model"] == OPENAI_MODEL_ID and config["reasoning_effort"] == "none"
    assert config["temperature"] == 0.0 and config["cost_limit_usd"] == COST_LIMIT_USD
    assert config["price_per_mtok_usd"] == {"input": 0.75, "cached_input": 0.075, "output": 4.50}
