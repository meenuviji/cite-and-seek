"""Ollama generator (decision 20): pinned digest, request options, stop handling. No live server."""

import json

import httpx
import pytest

from cite_and_seek.cli import DEFAULT_K
from cite_and_seek.generation import (FIXED_PROMPT_TOKENS, MAX_TOKENS, OLLAMA_MODEL_DIGEST,
                                      OLLAMA_MODEL_TAG, OLLAMA_NUM_CTX, OLLAMA_NUM_PREDICT,
                                      OLLAMA_PROBE_NUM_CTX, OLLAMA_SEED, QUESTION_ALLOWANCE_TOKENS,
                                      SIZING_K, TOP_K_CHUNK_TOKENS, ClosedBookOllamaGenerator,
                                      ContextOverflowError, GenerationError, GeneratorSetupError,
                                      OllamaGenerator, check_context, generation_config,
                                      size_num_ctx)


def fake_ollama(chat_body: dict | None = None, digest: str = OLLAMA_MODEL_DIGEST, sent: list | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": OLLAMA_MODEL_TAG, "digest": digest}]})
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.0.0-test"})
        if sent is not None:
            sent.append(json.loads(request.content))
        return httpx.Response(200, json=chat_body)
    return httpx.Client(base_url="http://test", transport=httpx.MockTransport(handler))


def chat(content: str, done_reason: str = "stop", prompt: int = 100, out: int = 20) -> dict:
    return {"model": OLLAMA_MODEL_TAG, "message": {"role": "assistant", "content": content},
            "done_reason": done_reason, "prompt_eval_count": prompt, "eval_count": out}


def test_request_pins_temperature_seed_and_context():
    sent = []
    answer = OllamaGenerator(fake_ollama(chat("Answer [a.py:1-2]"), sent=sent)).generate("Q?", [])
    options = sent[0]["options"]
    assert options["temperature"] == 0.0 and options["seed"] == OLLAMA_SEED
    assert options["num_ctx"] == OLLAMA_NUM_CTX and options["num_predict"] == OLLAMA_NUM_PREDICT
    assert sent[0]["stream"] is False
    assert sent[0]["model"] == OLLAMA_MODEL_TAG
    assert not answer.abstained and answer.input_tokens == 100 and answer.output_tokens == 20


def test_abstention_detected():
    answer = OllamaGenerator(fake_ollama(chat("ABSTAIN: no chunk says."))).generate("Q?", [])
    assert answer.abstained


def test_changed_digest_refuses_before_generating():
    with pytest.raises(GeneratorSetupError, match="does not match"):
        OllamaGenerator(fake_ollama(digest="0" * 64))


def test_truncated_output_raises():
    with pytest.raises(GenerationError, match="done_reason=length"):
        OllamaGenerator(fake_ollama(chat("partial", done_reason="length"))).generate("Q?", [])


def test_reaching_num_ctx_stops_the_run_not_just_the_question():
    body = chat("x", prompt=OLLAMA_NUM_CTX - 5, out=5)
    with pytest.raises(ContextOverflowError):
        OllamaGenerator(fake_ollama(body)).generate("Q?", [])
    assert not issubclass(ContextOverflowError, GenerationError)  # run_stage must not catch it per question


def test_check_context_requires_room_for_the_full_answer_budget():
    check_context(OLLAMA_NUM_CTX - OLLAMA_NUM_PREDICT)
    with pytest.raises(ContextOverflowError):
        check_context(OLLAMA_NUM_CTX - OLLAMA_NUM_PREDICT + 1)
    with pytest.raises(ContextOverflowError):  # a count at the probe window may itself be truncated
        check_context(OLLAMA_PROBE_NUM_CTX, num_ctx=10**6)


def test_preflight_counts_with_full_window_and_refuses_long_prompts():
    sent = []
    generator = OllamaGenerator(fake_ollama(chat("x", prompt=OLLAMA_NUM_CTX), sent=sent))
    with pytest.raises(ContextOverflowError):
        generator.preflight([generator.prompt("Q?", [])])
    assert sent[0]["options"]["num_ctx"] == OLLAMA_PROBE_NUM_CTX
    assert sent[0]["options"]["num_predict"] == 1


def test_warm_up_uses_run_num_ctx():
    # A different num_ctx makes Ollama reload the model, which would undo the warm-up.
    sent = []
    OllamaGenerator(fake_ollama(chat("OK"), sent=sent)).warm_up()
    assert sent[0]["options"]["num_ctx"] == OLLAMA_NUM_CTX


def test_num_ctx_comes_from_the_corpus_sizing_rule():
    # 226 + 1067 + 256 question + 64 margin + 4096 output = 5709 -> 6144
    assert size_num_ctx(FIXED_PROMPT_TOKENS, TOP_K_CHUNK_TOKENS) == OLLAMA_NUM_CTX == 6144
    assert QUESTION_ALLOWANCE_TOKENS == 256


def test_output_allowance_is_the_output_cap():
    assert OLLAMA_NUM_PREDICT == MAX_TOKENS == 4096


def test_sizing_k_matches_pipeline_k():
    assert SIZING_K == DEFAULT_K


def test_closed_book_sends_question_only():
    sent = []
    ClosedBookOllamaGenerator(fake_ollama(chat("ABSTAIN: x"), sent=sent)).generate("Q?", ["ignored"])
    assert "<context>" not in sent[0]["messages"][1]["content"]


def test_config_records_tag_and_digest():
    config = generation_config("ollama")
    assert config["model"] == OLLAMA_MODEL_TAG and config["model_digest"] == OLLAMA_MODEL_DIGEST
    assert config["num_ctx"] == OLLAMA_NUM_CTX and config["num_predict"] == OLLAMA_NUM_PREDICT
    assert config["num_ctx_sizing"]["question_allowance_tokens"] == 256
    assert config["price_per_mtok_usd"] == {"input": 0.0, "output": 0.0}
    assert generation_config("haiku")["model"] == "claude-haiku-4-5-20251001"
