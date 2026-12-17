"""Generator interface: the OpenAI default (decision 21), Ollama (decision 20), and Haiku (decision 9).

Zero-shot: the prompt has no examples (L9 allows them only from the dev set,
and adding them is a separate experiment).
"""

import hashlib
from dataclasses import dataclass
from typing import Protocol

import anthropic
import httpx
import openai

from cite_and_seek.corpus import Chunk
from cite_and_seek.retrieval import Hit

MODEL_ID = "claude-haiku-4-5-20251001"
TEMPERATURE = 0.0
# A ceiling, not a tuned value: hitting it raises instead of returning a truncated answer.
MAX_TOKENS = 4096

# Decision 20. The tag alone can be re-pulled to different weights, so the digest
# from `ollama list` (full form from /api/tags) is pinned and checked before use.
OLLAMA_URL = "http://localhost:11434"
OLLAMA_MODEL_TAG = "qwen2.5:7b-instruct"
OLLAMA_MODEL_DIGEST = "845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e"
OLLAMA_SEED = 2026

# Context window (decision 20). Ollama silently drops the start of a prompt longer
# than num_ctx, and silently shifts the context if prompt + answer outgrows it, so
# num_ctx is set on every request. It is sized from the prompt template and the
# corpus only, never from golden questions:
#   fixed prompt + the K largest corpus chunks + question allowance + margin
#   + output allowance, rounded up to a multiple of 1024.
# Every run's pre-flight measures its real prompts against it; it never changes it.
#
# Output allowance: one value is both the answer cap sent as num_predict and the
# output space reserved in num_ctx, so the two cannot disagree.
OLLAMA_NUM_PREDICT = MAX_TOKENS
# Question allowance: a fixed constant, not derived from golden questions. A longer
# question still runs if its whole prompt fits; the pre-flight decides.
QUESTION_ALLOWANCE_TOKENS = 256
# Covers tokens that merge differently where chunks and the question join the template.
CONTEXT_MARGIN_TOKENS = 64
# Retrieval depth the window is sized for; equals cli.DEFAULT_K (checked in tests).
SIZING_K = 5
# Measured by scripts/size_context.py in the model's own tokens (2026-12-10):
# the system prompt, chat template, and empty <context>/<question> wrappers ...
FIXED_PROMPT_TOKENS = 226
# ... and the sum of the SIZING_K largest corpus chunks, each with its <chunk> tag.
TOP_K_CHUNK_TOKENS = 1067  # largest five: 221, 219, 216, 206, 205


def size_num_ctx(fixed_prompt_tokens: int, top_k_chunk_tokens: int) -> int:
    needed = (fixed_prompt_tokens + top_k_chunk_tokens + QUESTION_ALLOWANCE_TOKENS
              + CONTEXT_MARGIN_TOKENS + OLLAMA_NUM_PREDICT)
    return -(-needed // 1024) * 1024


OLLAMA_NUM_CTX = size_num_ctx(FIXED_PROMPT_TOKENS, TOP_K_CHUNK_TOKENS)  # 5709 needed -> 6144
# Prompts are counted with this window, the model's maximum, so a count is never
# itself truncated. A count at this size fails the check.
OLLAMA_PROBE_NUM_CTX = 32768
OLLAMA_TIMEOUT_S = 600.0

# Decision 21. The dated snapshot from the models list, never the gpt-5.4-mini alias,
# which the vendor can repoint.
OPENAI_MODEL_ID = "gpt-5.4-mini-2026-03-17"
# Checked on the live API (2026-12-10): temperature is accepted only with reasoning
# effort "none" (with "low" the API returns 400 "Unsupported parameter: 'temperature'").
# Both are sent explicitly so a change of the server default cannot change the run.
OPENAI_REASONING_EFFORT = "none"
# Published limits for GPT-5.4 mini (OpenAI model page, 2026-12-10).
OPENAI_CONTEXT_WINDOW = 400_000
OPENAI_MAX_OUTPUT_TOKENS = MAX_TOKENS
OPENAI_TIMEOUT_S = 120.0
# Refuse any run whose upper-bound cost estimate exceeds this (decision 21).
COST_LIMIT_USD = 3.00

GENERATORS = ("openai", "ollama", "haiku")
DEFAULT_GENERATOR = "openai"
# USD per million tokens. Haiku: Anthropic list price as of 2026-10. OpenAI: published
# GPT-5.4 mini price as of 2026-12-10; cached input is billed at its own rate.
# Ollama runs locally.
PRICE_PER_MTOK = {"openai": {"input": 0.75, "cached_input": 0.075, "output": 4.50},
                  "haiku": {"input": 1.00, "output": 5.00},
                  "ollama": {"input": 0.0, "output": 0.0}}
ABSTAIN_PREFIX = "ABSTAIN:"

SYSTEM_PROMPT = """\
You answer questions about the source code and documentation of an ecommerce API. The user message contains context chunks retrieved from the codebase, each in a <chunk> tag with a source file path and a line range, followed by a question.

Rules:
1. Use only information stated in the chunks. Do not use outside knowledge about this codebase, the libraries it uses, or how similar systems usually work. If answering would require guessing or filling a gap the chunks leave open, treat the answer as not contained in the chunks.
2. Cite every factual claim with the chunk that supports it, in the form [path:start-end], copying the source and lines attributes exactly. Cite only chunks you used.
3. If the chunks do not contain enough information to answer the question, reply with exactly one line and nothing else:
ABSTAIN: <one sentence stating what information is missing>
Do not combine an abstention with a partial answer.
4. Otherwise, answer directly and concisely."""


def _replace_once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise RuntimeError(f"prompt variant: expected exactly one occurrence of {old[:40]!r}")
    return text.replace(old, new)


# Decision 24 (v0.3 preregistration): the single variable is the abstention criterion, which
# spans rule 1's last sentence and rule 3's condition. Built from SYSTEM_PROMPT by exactly
# those two replacements, so nothing else can differ.
SYSTEM_PROMPT_V03_RELAXED = _replace_once(
    _replace_once(
        SYSTEM_PROMPT,
        " If answering would require guessing or filling a gap the chunks leave open, treat the "
        "answer as not contained in the chunks.",
        ""),
    "3. If the chunks do not contain enough information to answer the question, reply with "
    "exactly one line and nothing else:",
    "3. Answer if the retrieved chunks directly support the core of the answer, even if some "
    "details are missing. State plainly which parts the chunks do not support. Abstain only if "
    "no chunk supports the core answer. To abstain, reply with exactly one line and nothing else:")

# Selectable generation prompts. v02 is the default and the official v0.2 prompt; the variant
# is for the official generator only (decision 24).
PROMPTS = {"v02": SYSTEM_PROMPT, "v03-relaxed": SYSTEM_PROMPT_V03_RELAXED}
DEFAULT_PROMPT = "v02"


@dataclass(frozen=True)
class Answer:
    text: str
    abstained: bool
    model: str
    stop_reason: str
    input_tokens: int
    output_tokens: int
    request_id: str | None
    # Reported by OpenAI only; 0 elsewhere. cached is part of input, reasoning part of output.
    cached_input_tokens: int = 0
    reasoning_tokens: int = 0


def cost_usd(input_tokens: int, output_tokens: int, cached_input_tokens: int, price: dict) -> float:
    """Cost of one answer at the recorded prices; cached input at its own rate if it has one."""
    cached = cached_input_tokens if "cached_input" in price else 0
    return ((input_tokens - cached) * price["input"] + cached * price.get("cached_input", 0.0)
            + output_tokens * price["output"]) / 1e6


class GenerationError(RuntimeError):
    """Raised when the model stops for a reason other than finishing its answer."""


class GeneratorSetupError(RuntimeError):
    """Raised before any question when the pinned local model is missing or changed."""


class CostLimitError(RuntimeError):
    """The run's upper-bound cost estimate exceeds COST_LIMIT_USD. Raised before any answer."""


class ContextOverflowError(RuntimeError):
    """A prompt plus the answer budget does not fit num_ctx. Stops the whole run.

    Deliberately not a GenerationError: run_stage records those per question and
    continues, and truncation must never pass as an ordinary per-question error.
    """


def required_context(prompt_tokens: int) -> int:
    """Tokens one request can occupy: the prompt plus the full output allowance."""
    return prompt_tokens + OLLAMA_NUM_PREDICT


def check_context(max_prompt_tokens: int, num_ctx: int = OLLAMA_NUM_CTX) -> None:
    if max_prompt_tokens >= OLLAMA_PROBE_NUM_CTX or required_context(max_prompt_tokens) > num_ctx:
        raise ContextOverflowError(
            f"largest prompt is {max_prompt_tokens} tokens; with the {OLLAMA_NUM_PREDICT}-token "
            f"output allowance it needs {required_context(max_prompt_tokens)}, but num_ctx is {num_ctx}")


class Generator(Protocol):
    def generate(self, question: str, hits: list[Hit]) -> Answer: ...


def format_chunk(chunk: Chunk) -> str:
    return (f'<chunk source="{chunk.source_path}" lines="{chunk.start_line}-{chunk.end_line}">\n'
            f"{chunk.text.rstrip()}\n</chunk>")


def build_user_message(question: str, hits: list[Hit]) -> str:
    """Chunks in retrieval-rank order, then the question."""
    chunks = "\n".join(format_chunk(hit.chunk) for hit in hits)
    return f"<context>\n{chunks}\n</context>\n\n<question>\n{question}\n</question>"


class HaikuGenerator:
    def __init__(self, client: anthropic.Anthropic | None = None) -> None:
        self.client = client or anthropic.Anthropic()

    def generate(self, question: str, hits: list[Hit]) -> Answer:
        return self._complete(SYSTEM_PROMPT, build_user_message(question, hits))

    def _complete(self, system: str, user_message: str) -> Answer:
        response = self.client.messages.create(
            model=MODEL_ID,
            max_tokens=MAX_TOKENS,
            # anthropic 1.x dropped temperature from the signature; Haiku 4.5 still
            # honours it in the request body, and decision 9 requires it.
            extra_body={"temperature": TEMPERATURE},
            system=system,
            messages=[{"role": "user", "content": user_message}],
        )
        if response.stop_reason != "end_turn":
            raise GenerationError(
                f"stop_reason={response.stop_reason} (request {response._request_id})"
            )
        text = "".join(block.text for block in response.content if block.type == "text").strip()
        return Answer(
            text=text,
            abstained=text.startswith(ABSTAIN_PREFIX),
            model=response.model,
            stop_reason=response.stop_reason,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            request_id=response._request_id,
        )


# Closed-book baseline (L13): same model and settings, no retrieved chunks. The
# prompt is SYSTEM_PROMPT without the chunk and citation rules.
CLOSED_BOOK_SYSTEM_PROMPT = """\
You answer questions about the source code and documentation of an ecommerce API. No code or documentation is provided with the question.

Rules:
1. If you do not know the answer, or answering would require guessing, reply with exactly one line and nothing else:
ABSTAIN: <one sentence stating what information is missing>
Do not combine an abstention with a partial answer.
2. Otherwise, answer directly and concisely."""

# Closed-book knowledge variant (decision 22, correcting L13): same model and settings,
# no retrieved chunks, no abstention rule, no citation rule. The repository is named
# so the model can use whatever it knows about it; this is the strongest honest
# closed-book baseline. The abstention variant above is kept and reported as
# abstention discipline.
CLOSED_BOOK_KNOWLEDGE_SYSTEM_PROMPT = """You answer questions about the source code and documentation of the open-source ecommerce API in the GitHub repository Franklindot04/ecommerce-api. No code or documentation is provided with the question. Answer from your own knowledge, directly and concisely."""


class ClosedBookHaikuGenerator(HaikuGenerator):
    def generate(self, question: str, hits: list[Hit]) -> Answer:
        # hits are ignored by design: the baseline sees the question only.
        return self._complete(CLOSED_BOOK_SYSTEM_PROMPT, f"<question>\n{question}\n</question>")


class OllamaGenerator:
    """qwen2.5:7b-instruct through Ollama's local HTTP API (decision 20).

    Same system prompt and user message as HaikuGenerator, so only the model changes.
    """

    def __init__(self, client: httpx.Client | None = None) -> None:
        self.client = client or httpx.Client(base_url=OLLAMA_URL, timeout=OLLAMA_TIMEOUT_S)
        self.server_version = self._verify_model()

    def _verify_model(self) -> str:
        try:
            tags = self.client.get("/api/tags")
            tags.raise_for_status()
            server = self.client.get("/api/version")
            server.raise_for_status()
        except httpx.HTTPError as error:
            raise GeneratorSetupError(
                f"Ollama not reachable at {OLLAMA_URL} ({type(error).__name__}); run `ollama serve`"
            ) from error
        digests = {m["name"]: m["digest"] for m in tags.json().get("models", [])}
        if OLLAMA_MODEL_TAG not in digests:
            raise GeneratorSetupError(
                f"{OLLAMA_MODEL_TAG} is not pulled; run `ollama pull {OLLAMA_MODEL_TAG}`")
        if digests[OLLAMA_MODEL_TAG] != OLLAMA_MODEL_DIGEST:
            raise GeneratorSetupError(
                f"{OLLAMA_MODEL_TAG} digest {digests[OLLAMA_MODEL_TAG][:12]} does not match "
                f"pinned {OLLAMA_MODEL_DIGEST[:12]}")
        return server.json()["version"]

    def prompt(self, question: str, hits: list[Hit]) -> tuple[str, str]:
        """(system, user) exactly as generate() sends them, so counts match what runs."""
        return SYSTEM_PROMPT, build_user_message(question, hits)

    def generate(self, question: str, hits: list[Hit]) -> Answer:
        return self._complete(*self.prompt(question, hits))

    def _chat(self, system: str, user_message: str, num_ctx: int, num_predict: int) -> dict:
        response = self.client.post("/api/chat", json={
            "model": OLLAMA_MODEL_TAG,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user_message}],
            "stream": False,
            "options": {"temperature": TEMPERATURE, "seed": OLLAMA_SEED,
                        "num_ctx": num_ctx, "num_predict": num_predict},
        })
        response.raise_for_status()
        return response.json()

    def count_prompt_tokens(self, system: str, user_message: str) -> int:
        """Exact prompt length in the model's tokens, chat template included.

        Ollama 0.40 has no tokenize endpoint, so this is a 1-token generation with
        the model's full window; prompt_eval_count is then the untruncated length.
        """
        return self._chat(system, user_message, OLLAMA_PROBE_NUM_CTX, 1)["prompt_eval_count"]

    def preflight(self, prompts: list[tuple[str, str]]) -> int:
        """Count every prompt of the run; raise ContextOverflowError before any answer if one won't fit."""
        max_prompt = max(self.count_prompt_tokens(*p) for p in prompts)
        check_context(max_prompt)
        return max_prompt

    def warm_up(self) -> None:
        """Load the model with the run's num_ctx (a different num_ctx reloads it). Not timed or recorded."""
        self._chat("Reply with OK.", "OK?", OLLAMA_NUM_CTX, 1)

    def _complete(self, system: str, user_message: str) -> Answer:
        body = self._chat(system, user_message, OLLAMA_NUM_CTX, OLLAMA_NUM_PREDICT)
        input_tokens = body.get("prompt_eval_count", 0)
        output_tokens = body.get("eval_count", 0)
        # Backstop for the preflight: reaching num_ctx means truncation or a context shift.
        if input_tokens + output_tokens >= OLLAMA_NUM_CTX:
            raise ContextOverflowError(
                f"request reached num_ctx {OLLAMA_NUM_CTX} ({input_tokens}+{output_tokens} tokens)")
        if body.get("done_reason") != "stop":
            raise GenerationError(f"done_reason={body.get('done_reason')}")
        text = body["message"]["content"].strip()
        return Answer(
            text=text,
            abstained=text.startswith(ABSTAIN_PREFIX),
            model=body["model"],
            stop_reason=body["done_reason"],
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            request_id=None,  # Ollama has no request IDs
        )


class ClosedBookOllamaGenerator(OllamaGenerator):
    def prompt(self, question: str, hits: list[Hit]) -> tuple[str, str]:
        # hits are ignored by design: the baseline sees the question only.
        return CLOSED_BOOK_SYSTEM_PROMPT, f"<question>\n{question}\n</question>"


class OpenAIGenerator:
    """GPT-5.4 mini through the OpenAI Responses API (decision 21).

    Same system prompt and user message as the other generators, so only the model changes.
    """

    def __init__(self, client: openai.OpenAI | None = None, prompt_name: str = DEFAULT_PROMPT) -> None:
        if prompt_name not in PROMPTS:
            raise ValueError(f"unknown prompt {prompt_name!r}; choose from {tuple(PROMPTS)}")
        self.system_prompt = PROMPTS[prompt_name]
        try:
            self.client = client or openai.OpenAI(timeout=OPENAI_TIMEOUT_S)
        except openai.OpenAIError as error:  # no key: the message never contains one
            raise GeneratorSetupError(
                "OPENAI_API_KEY is not set (expected in .env at the repository root)") from error

    def prompt(self, question: str, hits: list[Hit]) -> tuple[str, str]:
        """(system, user) exactly as generate() sends them, so counts match what runs."""
        return self.system_prompt, build_user_message(question, hits)

    def generate(self, question: str, hits: list[Hit]) -> Answer:
        return self._complete(*self.prompt(question, hits))

    def _request(self, system: str, user_message: str) -> dict:
        """Every setting that shapes the answer, shared by counting and generation."""
        return {"model": OPENAI_MODEL_ID, "instructions": system,
                "input": [{"role": "user", "content": user_message}],
                "reasoning": {"effort": OPENAI_REASONING_EFFORT},
                # "disabled" makes an oversized prompt an error instead of silently dropping input.
                "truncation": "disabled"}

    def count_prompt_tokens(self, system: str, user_message: str) -> int:
        """Exact input length from the API's token-count endpoint; no answer is generated."""
        return self.client.responses.input_tokens.count(**self._request(system, user_message)).input_tokens

    def preflight(self, prompts: list[tuple[str, str]]) -> list[int]:
        """Count every prompt of the run; raise before any answer if one won't fit or the run costs too much.

        Same rule as Ollama (decision 20): the largest prompt plus the full output
        allowance must fit the context window. Returns the per-prompt counts.
        """
        counts = [self.count_prompt_tokens(*p) for p in prompts]
        needed = max(counts) + OPENAI_MAX_OUTPUT_TOKENS
        if needed > OPENAI_CONTEXT_WINDOW:
            raise ContextOverflowError(
                f"largest prompt is {max(counts)} tokens; with the {OPENAI_MAX_OUTPUT_TOKENS}-token "
                f"output allowance it needs {needed}, but the context window is {OPENAI_CONTEXT_WINDOW}")
        estimate = estimate_cost_usd(counts)
        if estimate > COST_LIMIT_USD:
            raise CostLimitError(
                f"estimated cost ${estimate:.2f} for {len(counts)} prompts exceeds the "
                f"${COST_LIMIT_USD:.2f} limit")
        return counts

    def _complete(self, system: str, user_message: str) -> Answer:
        response = self.client.responses.create(
            **self._request(system, user_message),
            temperature=TEMPERATURE,
            max_output_tokens=OPENAI_MAX_OUTPUT_TOKENS,
            store=False,
        )
        if response.status != "completed":
            reason = response.incomplete_details.reason if response.incomplete_details else None
            raise GenerationError(
                f"status={response.status} reason={reason} (request {response._request_id})")
        usage = response.usage
        text = response.output_text.strip()
        return Answer(
            text=text,
            abstained=text.startswith(ABSTAIN_PREFIX),
            model=response.model,  # the snapshot that actually answered; recorded per run
            stop_reason=response.status,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            request_id=response._request_id,
            cached_input_tokens=usage.input_tokens_details.cached_tokens or 0,
            reasoning_tokens=usage.output_tokens_details.reasoning_tokens or 0,
        )


class ClosedBookOpenAIGenerator(OpenAIGenerator):
    def prompt(self, question: str, hits: list[Hit]) -> tuple[str, str]:
        # hits are ignored by design: the baseline sees the question only.
        return CLOSED_BOOK_SYSTEM_PROMPT, f"<question>\n{question}\n</question>"


class ClosedBookKnowledgeOpenAIGenerator(OpenAIGenerator):
    def prompt(self, question: str, hits: list[Hit]) -> tuple[str, str]:
        # Same user message as the abstention variant; only the system prompt differs.
        return CLOSED_BOOK_KNOWLEDGE_SYSTEM_PROMPT, f"<question>\n{question}\n</question>"


def estimate_cost_usd(prompt_tokens: list[int]) -> float:
    """Upper bound for a run: every input token uncached, every answer at the full output cap."""
    price = PRICE_PER_MTOK["openai"]
    return (sum(prompt_tokens) * price["input"]
            + len(prompt_tokens) * OPENAI_MAX_OUTPUT_TOKENS * price["output"]) / 1e6


def make_generator(name: str = DEFAULT_GENERATOR, closed_book: bool = False,
                   knowledge: bool = False, prompt_name: str = DEFAULT_PROMPT) -> Generator:
    if prompt_name != DEFAULT_PROMPT:
        # Decision 24: the prompt variant is for the official generator's RAG runs only.
        if closed_book or knowledge:
            raise ValueError("--prompt applies to RAG runs only, not to closed-book variants")
        if name != "openai":
            raise ValueError(f"prompt {prompt_name!r} is implemented for openai only")
        return OpenAIGenerator(prompt_name=prompt_name)
    if knowledge:
        # Built for the official generator only (decision 22).
        if name != "openai":
            raise ValueError("the closed-book knowledge variant is implemented for openai only")
        return ClosedBookKnowledgeOpenAIGenerator()
    if name == "openai":
        return ClosedBookOpenAIGenerator() if closed_book else OpenAIGenerator()
    if name == "ollama":
        return ClosedBookOllamaGenerator() if closed_book else OllamaGenerator()
    if name == "haiku":
        return ClosedBookHaikuGenerator() if closed_book else HaikuGenerator()
    raise ValueError(f"unknown generator {name!r}; choose from {GENERATORS}")


def generation_config(name: str = DEFAULT_GENERATOR, prompt_name: str = DEFAULT_PROMPT) -> dict:
    """What every results file records about generation (pinned identifiers only)."""
    common = {"generator": name, "temperature": TEMPERATURE, "max_tokens": MAX_TOKENS,
              "system_prompt_name": prompt_name,
              "system_prompt_sha256": hashlib.sha256(PROMPTS[prompt_name].encode("utf-8")).hexdigest(),
              "price_per_mtok_usd": PRICE_PER_MTOK[name]}
    if name == "haiku":
        return {"model": MODEL_ID, **common}
    if name == "openai":
        return {"model": OPENAI_MODEL_ID, "api": "responses",
                "reasoning_effort": OPENAI_REASONING_EFFORT,
                "temperature_note": "accepted only with reasoning effort none (live API, 2026-12-10)",
                "max_output_tokens": OPENAI_MAX_OUTPUT_TOKENS, "truncation": "disabled",
                "store": False, "context_window": OPENAI_CONTEXT_WINDOW,
                "cost_limit_usd": COST_LIMIT_USD, **common}
    if name == "ollama":
        return {"model": OLLAMA_MODEL_TAG, "model_digest": OLLAMA_MODEL_DIGEST,
                "seed": OLLAMA_SEED, "endpoint": "/api/chat", "num_ctx": OLLAMA_NUM_CTX,
                "num_predict": OLLAMA_NUM_PREDICT,
                "num_ctx_sizing": {
                    "source": "prompt template and corpus only (decision 20)",
                    "fixed_prompt_tokens": FIXED_PROMPT_TOKENS, "k": SIZING_K,
                    "top_k_chunk_tokens": TOP_K_CHUNK_TOKENS,
                    "question_allowance_tokens": QUESTION_ALLOWANCE_TOKENS,
                    "margin_tokens": CONTEXT_MARGIN_TOKENS,
                    "output_allowance_tokens": OLLAMA_NUM_PREDICT},
                **common}
    raise ValueError(f"unknown generator {name!r}; choose from {GENERATORS}")
