"""Investigation loop, terminal states, retries, trace, and the OpenAI adapter
(contract sections 1, 5, 7, 8, 10)."""

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import openai

from cite_and_seek.agent import tools
from cite_and_seek.agent.budget import ALL_TOOLS, TERMINAL_TOOLS, Budget, BudgetExceeded
from cite_and_seek.agent.ledger import Ledger
from cite_and_seek.agent.policy import Policy
from cite_and_seek.agent.validator import Citation, validate
from cite_and_seek.generation import (OPENAI_MAX_OUTPUT_TOKENS, OPENAI_MODEL_ID, OPENAI_REASONING_EFFORT,
                                      PRICE_PER_MTOK, TEMPERATURE, GeneratorSetupError, cost_usd)
from cite_and_seek.retrieval import Retriever

HALT_REASONS = ("budget", "wallclock", "policy_refusals", "no_tool_call", "api_error",
                "validation_failed_twice")
MAX_VALIDATION_FAILURES = 2
FINAL_TURN_FORMS = ("allowed_tools", "restricted_tools")
# Fault injection for the live controlled failure (contract section 13): the tools offered in that run.
# Never in an evaluation run.
FAULTS = {"grep-only": frozenset({"grep", "propose_answer", "abstain"})}

# The v02 rules (generation.SYSTEM_PROMPT, rules 1-4) restated for tools (contract section 1):
# "chunks" covers semantic_search chunks and read_file lines, and an abstention is a call to
# abstain(reason) instead of an ABSTAIN: line. Revised at most twice on the tuning split (decision 26).
AGENT_INSTRUCTIONS = """\
You answer questions about the source code and documentation of an ecommerce API. You investigate the codebase with tools: semantic_search returns chunks of code and documentation, each with a file path and a line range; grep finds the lines that contain a literal string; read_file returns numbered lines of a file. You end your work by calling propose_answer or abstain.

Investigation strategy: before proposing an answer, check that the lines you will cite contain everything the answer depends on. If the answer depends on a name defined elsewhere, such as a constant, mapping, enum, class or function, use grep to find where it is defined and read_file to read the definition. If the question asks whether something ever happens or exists, search the corpus with grep before concluding; an absence can only be concluded after a search finds nothing. Abstain only after these checks.

Rules:
1. Use only information stated in the chunks returned by semantic_search and the lines returned by read_file. Do not use outside knowledge about this codebase, the libraries it uses, or how similar systems usually work. If answering would require guessing or filling a gap that these leave open, treat the answer as not contained in them. A grep hit only shows that a line exists; read the lines with read_file before relying on them.
2. Cite every factual claim with the chunk or lines that support it, in the form [path:start-end], using a path and a line range exactly as semantic_search or read_file returned them. Cite only evidence you used. Pass the same citations, without brackets, as the citations argument of propose_answer. The citations list must contain exactly the same citations as the bracketed citations in the answer text, with identical paths and line ranges: every [path:start-end] in the answer appears in the list, and every entry in the list appears in the answer. Write the answer first, then copy each bracketed citation from it into the list.
3. If the chunks and lines do not contain enough information to answer the question, call abstain with one sentence stating what information is missing. Do not combine an abstention with a partial answer.
4. Otherwise, call propose_answer, answering directly and concisely."""
AGENT_INSTRUCTIONS_SHA256 = hashlib.sha256(AGENT_INSTRUCTIONS.encode("utf-8")).hexdigest()


def _function(name: str, description: str, properties: dict) -> dict:
    return {"type": "function", "name": name, "description": description, "strict": True,
            "parameters": {"type": "object", "properties": properties,
                           "required": list(properties), "additionalProperties": False}}


TOOL_SCHEMAS = {
    "semantic_search": _function(
        "semantic_search", "Return the 5 corpus chunks most similar to the query, each with its path and line range.",
        {"query": {"type": "string"}}),
    "grep": _function(
        "grep", "Find lines containing a literal string, case-insensitive (not a regular expression). Returns at "
                "most 20 hits as path:line: text, with the total count. At most 200 characters.",
        {"pattern": {"type": "string"}}),
    "read_file": _function(
        "read_file", "Return lines start to end (1-indexed, inclusive, at most 200) of a corpus file, numbered.",
        {"path": {"type": "string"}, "start": {"type": "integer"}, "end": {"type": "integer"}}),
    "propose_answer": _function(
        "propose_answer", "End with an answer. Every citation in the answer must also be in citations, as "
                          "path:start-end, within lines you received from semantic_search or read_file.",
        {"answer": {"type": "string"}, "citations": {"type": "array", "items": {"type": "string"}}}),
    "abstain": _function(
        "abstain", "End without an answer, stating in one sentence what information is missing.",
        {"reason": {"type": "string"}}),
}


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
    reasoning_tokens: int = 0
    model: str | None = None  # the model ID the response reported (decision 21)


@dataclass(frozen=True)
class AgentRequest:
    instructions: str
    input: list
    tools: tuple[str, ...]  # tool definitions sent, by name
    tool_choice: str | dict  # "required", or the allowed_tools form on the final turn
    parallel_tool_calls: bool


class ModelAPIError(Exception):
    """The LLM API failed. Transient errors (429, 5xx, connection errors) are retried at most twice,
    with backoff RETRY_BACKOFF_S, each attempt given only the time left; otherwise the run halts
    with api_error."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status  # HTTP status, or None for a connection error


class ModelTimeout(Exception):
    """The request timeout (the time left in the question) passed; the run halts with wallclock."""


RETRY_BACKOFF_S = (1.0, 2.0)


def is_transient(error: ModelAPIError) -> bool:
    """True for HTTP 429, 5xx, and connection errors (status None)."""
    return error.status is None or error.status == 429 or error.status >= 500


class Model(Protocol):
    def count_input_tokens(self, request: AgentRequest, *, timeout_s: float) -> int: ...
    def respond(self, request: AgentRequest, *, timeout_s: float) -> ModelTurn:
        """timeout_s: the time left in the question's 120 s."""
        ...


class OpenAIAgentModel:
    """The Responses API adapter (contract section 1). Builds its client with max_retries=0, passes
    timeout_s as the request timeout, and raises ModelAPIError (with status) or ModelTimeout."""

    def __init__(self, client: openai.OpenAI | None = None) -> None:
        try:
            self.client = client or openai.OpenAI(max_retries=0)
        except openai.OpenAIError as error:  # no key: the message never contains one
            raise GeneratorSetupError(
                "OPENAI_API_KEY is not set (expected in .env at the repository root)") from error

    @staticmethod
    def _request(request: AgentRequest) -> dict:
        """Every setting that shapes the answer, shared by counting and generation."""
        return {"model": OPENAI_MODEL_ID, "instructions": request.instructions, "input": request.input,
                "tools": [TOOL_SCHEMAS[name] for name in request.tools], "tool_choice": request.tool_choice,
                "parallel_tool_calls": request.parallel_tool_calls,
                "reasoning": {"effort": OPENAI_REASONING_EFFORT}, "truncation": "disabled"}

    def _call(self, send):
        try:
            return send()
        except openai.APITimeoutError as error:  # a subclass of APIConnectionError: checked first
            raise ModelTimeout(str(error)) from error
        except openai.APIConnectionError as error:
            raise ModelAPIError(str(error), status=None) from error
        except openai.APIStatusError as error:
            raise ModelAPIError(str(error), status=error.status_code) from error

    def count_input_tokens(self, request: AgentRequest, *, timeout_s: float) -> int:
        return self._call(lambda: self.client.responses.input_tokens.count(
            **self._request(request), timeout=timeout_s)).input_tokens

    def respond(self, request: AgentRequest, *, timeout_s: float) -> ModelTurn:
        response = self._call(lambda: self.client.responses.create(
            **self._request(request), temperature=TEMPERATURE, max_output_tokens=OPENAI_MAX_OUTPUT_TOKENS,
            store=False, timeout=timeout_s))
        usage = response.usage
        calls = [item for item in response.output if item.type == "function_call"]
        tool_call = None
        if calls and response.status == "completed":
            call = calls[0]
            try:
                arguments = json.loads(call.arguments)
            except json.JSONDecodeError:
                arguments = {"_unparsed": call.arguments}  # the policy refuses it, traced
            tool_call = ToolCall(call.name, arguments if isinstance(arguments, dict) else {"_unparsed": arguments},
                                 call.call_id)
        details = usage.output_tokens_details
        return ModelTurn(tool_call=tool_call, input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
                         cached_input_tokens=usage.input_tokens_details.cached_tokens or 0,
                         reasoning_tokens=(details.reasoning_tokens or 0) if details else 0,
                         model=response.model)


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
    # For evaluation records (decision 26); none of these changes how a run proceeds.
    response_models: tuple[str, ...] = ()  # sorted model IDs the responses reported
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    reasoning_tokens: int = 0
    tool_calls: dict[str, int] = field(default_factory=dict)  # every call the model made, by name, refused included
    refusals: int = 0  # policy refusals
    files_read: tuple[str, ...] = ()  # corpus paths returned by read_file
    files_grep_hit: tuple[str, ...] = ()  # corpus paths in the grep hits returned
    files_search_hit: tuple[str, ...] = ()  # corpus paths of the chunks semantic_search returned
    validation_errors: tuple[tuple[str, ...], ...] = ()  # verdict codes of each failed propose_answer, in order


def effective_tool_names(request: AgentRequest) -> frozenset[str]:
    """The tools the model may call in this request, under either final-turn form."""
    choice = request.tool_choice
    if isinstance(choice, dict) and choice.get("type") == "allowed_tools":
        return frozenset(tool["name"] for tool in choice["tools"])
    return frozenset(request.tools)


def build_request(input_items: list, *, final: bool, final_turn_form: str,
                  offered: frozenset[str] = ALL_TOOLS) -> AgentRequest:
    everything = tuple(sorted(offered))
    if not final:
        return AgentRequest(AGENT_INSTRUCTIONS, list(input_items), everything, "required", False)
    terminal = tuple(sorted(TERMINAL_TOOLS))
    if final_turn_form == "allowed_tools":
        choice = {"type": "allowed_tools", "mode": "required",
                  "tools": [{"type": "function", "name": name} for name in terminal]}
        return AgentRequest(AGENT_INSTRUCTIONS, list(input_items), everything, choice, False)
    return AgentRequest(AGENT_INSTRUCTIONS, list(input_items), terminal, "required", False)


def _chunks_summary(hits) -> str:
    """Trace summary only (contract section 10); the model sees _render_chunks."""
    return f"{len(hits)} chunks: " + ", ".join(
        f"{h.chunk.corpus_path}:{h.chunk.start_line}-{h.chunk.end_line}" for h in hits)


def _render_chunks(hits) -> str:
    if not hits:
        return "no chunks"
    return "\n".join(f'<chunk path="{h.chunk.corpus_path}" lines="{h.chunk.start_line}-{h.chunk.end_line}">\n'
                     f"{h.chunk.text.rstrip()}\n</chunk>" for h in hits)


def _render_grep(result) -> str:
    if not result.total:
        return "no matches"
    lines = [f"{h.path}:{h.line}: {h.text}" for h in result.hits]
    if result.total > len(result.hits):
        lines.append(f"(showing {len(result.hits)} of {result.total} matches)")
    return "\n".join(lines)


def _render_lines(file_lines) -> str:
    return "\n".join([f"{file_lines.path} lines {file_lines.start}-{file_lines.end}:"]
                     + [f"{n}: {line}" for n, line in enumerate(file_lines.lines, start=file_lines.start)])


class _Halt(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class _Run:
    def __init__(self, question, model, corpus_root, retriever, trace_dir, excluded_paths, clock, sleep,
                 final_turn_form, fault, evaluation):
        if final_turn_form not in FINAL_TURN_FORMS:
            raise ValueError(f"final_turn_form must be one of {FINAL_TURN_FORMS}")
        if fault is not None and evaluation:
            raise ValueError("fault injection is refused in evaluation runs")
        if fault is not None and fault not in FAULTS:
            raise ValueError(f"fault must be one of {tuple(FAULTS)}")
        self.fault = fault
        self.offered = FAULTS[fault] if fault else ALL_TOOLS
        self.model, self.retriever, self.clock, self.sleep = model, retriever, clock, sleep
        self.corpus_root = Path(corpus_root)
        self.excluded_paths = frozenset(excluded_paths)
        self.final_turn_form = final_turn_form
        self.ledger = Ledger()  # fresh per question: no memory across questions
        self.policy = Policy(self.corpus_root, excluded_paths=self.excluded_paths, allowed_tools=self.offered)
        self.budget = Budget(clock=clock)
        self.cost = 0.0
        self.steps = 0
        self.tokens = {"input": 0, "output": 0, "cached_input": 0, "reasoning": 0}
        self.models: set[str] = set()
        self.tool_calls: dict[str, int] = {}
        self.refusals = 0
        self.files_read: set[str] = set()
        self.files_grep_hit: set[str] = set()
        self.files_search_hit: set[str] = set()
        self.validation_errors: list[tuple[str, ...]] = []
        self.validation_failures = 0
        self.input: list = [{"role": "user", "content": f"<question>\n{question}\n</question>"}]
        trace_dir = Path(trace_dir)
        trace_dir.mkdir(parents=True, exist_ok=True)
        self.trace_path = trace_dir / "trace.jsonl"

    # Trace
    def trace(self, tool, arguments, decision, summary) -> None:
        record = {"step": self.steps, "tool": tool, "arguments": arguments, "policy_decision": decision,
                  "cost_usd": round(self.cost, 8), "result_summary": summary, "fault": self.fault}
        with self.trace_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")

    # Model calls with the bounded retry (contract section 5)
    def with_retries(self, send):
        attempt = 0
        while True:
            try:
                return send(max(self.budget.time_left(), 0.0))
            except ModelTimeout:
                raise _Halt("wallclock")
            except ModelAPIError as error:
                if not is_transient(error) or attempt >= len(RETRY_BACKOFF_S):
                    raise _Halt("api_error")
                backoff = RETRY_BACKOFF_S[attempt]
                if self.budget.time_left() - backoff <= 0:
                    raise _Halt("api_error")
                self.sleep(backoff)
                attempt += 1

    def next_turn(self) -> ModelTurn:
        request = build_request(self.input, final=self.budget.is_final_turn(),
                                final_turn_form=self.final_turn_form, offered=self.offered)
        tokens = self.with_retries(lambda t: self.model.count_input_tokens(request, timeout_s=t))
        try:
            self.budget.before_model_call(self.cost, tokens)
        except BudgetExceeded as error:
            raise _Halt(error.reason)
        turn = self.with_retries(lambda t: self.model.respond(request, timeout_s=t))
        self.cost += cost_usd(turn.input_tokens, turn.output_tokens, turn.cached_input_tokens,
                              PRICE_PER_MTOK["openai"])
        for key, value in (("input", turn.input_tokens), ("output", turn.output_tokens),
                           ("cached_input", turn.cached_input_tokens), ("reasoning", turn.reasoning_tokens)):
            self.tokens[key] += value
        if turn.model:
            self.models.add(turn.model)
        return turn

    def reply(self, call: ToolCall, output: str) -> None:
        self.input.append({"type": "function_call", "call_id": call.call_id, "name": call.name,
                           "arguments": json.dumps(call.arguments)})
        self.input.append({"type": "function_call_output", "call_id": call.call_id, "output": output})

    def result(self, state, *, halt_reason=None, answer=None, citations=(), source_citations=(),
               abstain_reason=None) -> RunResult:
        return RunResult(state, halt_reason, answer, tuple(citations), tuple(source_citations), abstain_reason,
                         self.steps, self.cost, self.ledger, response_models=tuple(sorted(self.models)),
                         input_tokens=self.tokens["input"], output_tokens=self.tokens["output"],
                         cached_input_tokens=self.tokens["cached_input"],
                         reasoning_tokens=self.tokens["reasoning"], tool_calls=dict(self.tool_calls),
                         refusals=self.refusals, files_read=tuple(sorted(self.files_read)),
                         files_grep_hit=tuple(sorted(self.files_grep_hit)),
                         files_search_hit=tuple(sorted(self.files_search_hit)),
                         validation_errors=tuple(self.validation_errors))

    def run_tool(self, call: ToolCall) -> tuple[str, str]:
        """(output for the model, summary for the trace)."""
        args = call.arguments
        deadline = self.budget.deadline
        if call.name == "semantic_search":
            hits = [h for h in tools.semantic_search(self.retriever, args["query"], deadline=deadline,
                                                     clock=self.clock)
                    if h.chunk.corpus_path not in self.excluded_paths]
            for hit in hits:
                self.ledger.record_chunk(hit.chunk)
                self.files_search_hit.add(hit.chunk.corpus_path)
            return _render_chunks(hits), _chunks_summary(hits)
        if call.name == "grep":
            result = tools.grep(self.corpus_root, args["pattern"], excluded_paths=self.excluded_paths,
                                deadline=deadline, clock=self.clock)
            for hit in result.hits:
                self.ledger.record_seen(hit.path, hit.line, hit.text)
                self.files_grep_hit.add(hit.path)
            output = _render_grep(result)
            return output, output.splitlines()[0][:200]
        file_lines = tools.read_file(self.corpus_root, args["path"], args["start"], args["end"],
                                     deadline=deadline, clock=self.clock)
        self.ledger.record_read(file_lines.path, file_lines.start, file_lines.end, "\n".join(file_lines.lines))
        self.files_read.add(file_lines.path)
        output = _render_lines(file_lines)
        return output, output.splitlines()[0][:200]

    def loop(self) -> RunResult:
        while True:
            try:
                turn = self.next_turn()
            except _Halt as halt:
                self.trace(None, None, {"allowed": None, "reason": None}, f"halted: {halt.reason}")
                return self.result("halted", halt_reason=halt.reason)
            call = turn.tool_call
            if call is None:
                self.trace(None, None, {"allowed": None, "reason": None}, "halted: no_tool_call")
                return self.result("halted", halt_reason="no_tool_call")
            self.steps += 1
            self.tool_calls[call.name] = self.tool_calls.get(call.name, 0) + 1

            try:
                self.budget.before_tool_call(call.name)
            except BudgetExceeded as error:
                self.trace(call.name, call.arguments, {"allowed": False, "reason": str(error)},
                           f"halted: {error.reason}")
                return self.result("halted", halt_reason=error.reason)

            decision = self.policy.check(call.name, call.arguments)
            self.budget.record_tool_call(call.name, refused=not decision.allowed)
            policy_record = {"allowed": decision.allowed, "reason": decision.reason}
            if not decision.allowed:
                self.refusals += 1
                if self.policy.should_halt():
                    self.trace(call.name, call.arguments, policy_record,
                               f"refused: {decision.reason}; halted: policy_refusals")
                    return self.result("halted", halt_reason="policy_refusals")
                self.trace(call.name, call.arguments, policy_record, f"refused: {decision.reason}")
                self.reply(call, f"refused: {decision.reason}")
                continue

            if call.name == "abstain":
                self.trace(call.name, call.arguments, policy_record, "abstained")
                return self.result("abstained", abstain_reason=call.arguments["reason"])

            if call.name == "propose_answer":
                check = validate(call.arguments["answer"], call.arguments["citations"], self.ledger)
                if check.ok:
                    self.trace(call.name, call.arguments, policy_record, "answered")
                    return self.result("answered", answer=call.arguments["answer"], citations=check.citations,
                                       source_citations=check.source_citations)
                self.validation_failures += 1
                self.validation_errors.append(tuple(check.errors))
                failed = f"validation failed: {', '.join(check.errors)}"
                if self.validation_failures >= MAX_VALIDATION_FAILURES:
                    self.trace(call.name, call.arguments, policy_record,
                               f"{failed}; halted: validation_failed_twice")
                    return self.result("halted", halt_reason="validation_failed_twice")
                self.trace(call.name, call.arguments, policy_record, failed)
                self.reply(call, f"{failed}. Every citation must be path:start-end, appear both in the "
                                 f"answer and in citations, and lie within lines returned by semantic_search "
                                 f"or read_file (a grep hit is not enough). One more attempt is allowed.")
                continue

            try:
                output, summary = self.run_tool(call)
            except tools.ToolTimeout:
                self.trace(call.name, call.arguments, policy_record, "halted: wallclock")
                return self.result("halted", halt_reason="wallclock")
            except tools.ToolError as error:
                output = summary = f"error: {error}"
            self.trace(call.name, call.arguments, policy_record, summary)
            self.reply(call, output)


def run_question(question: str, *, model: Model, corpus_root: Path, retriever: Retriever,
                 trace_dir: Path, excluded_paths: frozenset[str] = frozenset(),
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep,
                 final_turn_form: str = "allowed_tools", fault: str | None = None,
                 evaluation: bool = False) -> RunResult:
    """Run one question with a fresh Ledger, Policy, and Budget; append every step to
    trace_dir/trace.jsonl (keys: step, tool, arguments, policy_decision, cost_usd,
    result_summary). final_turn_form is "allowed_tools" or, if the snapshot rejects that form,
    "restricted_tools" (contract section 1). `fault` (a key of FAULTS) narrows the tools offered for
    the live controlled failure (contract section 13); an evaluation run (evaluation=True) refuses it."""
    return _Run(question, model, corpus_root, retriever, trace_dir, excluded_paths, clock, sleep,
                final_turn_form, fault, evaluation).loop()
