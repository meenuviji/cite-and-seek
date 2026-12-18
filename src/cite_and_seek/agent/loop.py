"""Investigation loop, terminal states, trace (contract sections 7, 8, 10). Stub."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import openai

from cite_and_seek.agent.ledger import Ledger
from cite_and_seek.agent.validator import Citation
from cite_and_seek.retrieval import Retriever

HALT_REASONS = ("budget", "wallclock", "policy_refusals", "no_tool_call", "api_error",
                "validation_failed_twice")


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict
    call_id: str


@dataclass(frozen=True)
class ModelTurn:
    tool_call: ToolCall | None  # None: a plain-text reply (backstop only)
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int = 0


@dataclass(frozen=True)
class AgentRequest:
    instructions: str
    input: list
    tools: tuple[str, ...]  # tool definitions sent, by name
    tool_choice: str | dict  # "required", or the allowed_tools form on the final turn
    parallel_tool_calls: bool


class ModelAPIError(Exception):
    """The LLM API failed. Transient errors (429, 5xx, connection errors) are retried at most twice, with backoff
    RETRY_BACKOFF_S, each attempt given only the time left; otherwise the run halts with api_error."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status  # HTTP status, or None for a connection error


class ModelTimeout(Exception):
    """The request timeout (the time left in the question) passed; the run halts with wallclock."""


RETRY_BACKOFF_S = (1.0, 2.0)


def is_transient(error: ModelAPIError) -> bool:
    """True for HTTP 429, 5xx, and connection errors (status None)."""
    raise NotImplementedError


class Model(Protocol):
    def count_input_tokens(self, request: AgentRequest) -> int: ...
    def respond(self, request: AgentRequest, *, timeout_s: float) -> ModelTurn:
        """timeout_s: the time left in the question's 120 s."""
        ...


class OpenAIAgentModel:
    """The Responses API adapter (contract section 1). Builds its client with max_retries=0, passes
    timeout_s as the request timeout, and raises ModelAPIError (with status) or ModelTimeout."""

    def __init__(self, client: openai.OpenAI | None = None) -> None:
        raise NotImplementedError

    def count_input_tokens(self, request: AgentRequest) -> int:
        raise NotImplementedError

    def respond(self, request: AgentRequest, *, timeout_s: float) -> ModelTurn:
        raise NotImplementedError


@dataclass(frozen=True)
class RunResult:
    state: str  # "abstained", "answered", or "halted"
    halt_reason: str | None
    answer: str | None
    citations: tuple[Citation, ...]
    source_citations: tuple[Citation, ...]
    abstain_reason: str | None
    steps: int
    cost_usd: float
    ledger: Ledger


def effective_tool_names(request: AgentRequest) -> frozenset[str]:
    """The tools the model may call in this request, under either final-turn form."""
    raise NotImplementedError


def run_question(question: str, *, model: Model, corpus_root: Path, retriever: Retriever,
                 trace_dir: Path, excluded_paths: frozenset[str] = frozenset(),
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> RunResult:
    """Run one question with a fresh Ledger, Policy, and Budget; append every step to
    trace_dir/trace.jsonl (keys: step, tool, arguments, policy_decision, cost_usd,
    result_summary)."""
    raise NotImplementedError
