"""Budget, checked before every call (contract section 5)."""

import time
from collections.abc import Callable

from cite_and_seek.generation import OPENAI_MAX_OUTPUT_TOKENS, PRICE_PER_MTOK

TERMINAL_TOOLS = frozenset({"propose_answer", "abstain"})
ALL_TOOLS = frozenset({"semantic_search", "grep", "read_file"}) | TERMINAL_TOOLS
MAX_TOOL_CALLS = 8
MAX_COST_PER_QUESTION_USD = 0.50
RUN_LIMIT_USD = 25.00
WALLCLOCK_S = 120.0


class BudgetExceeded(Exception):
    """Raised before a call that would exceed a limit. `reason` is "budget" or "wallclock"."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason = reason


class RunCostLimitError(Exception):
    """The run's questions × per-question cap exceeds the $25 agent run limit."""


def call_upper_bound_usd(input_tokens: int) -> float:
    """Counted input at the uncached price plus 4096 output tokens at the output price."""
    price = PRICE_PER_MTOK["openai"]
    return (input_tokens * price["input"] + OPENAI_MAX_OUTPUT_TOKENS * price["output"]) / 1e6


def check_run_limit(n_questions: int) -> None:
    """Raise RunCostLimitError if n_questions × $0.50 exceeds $25."""
    bound = n_questions * MAX_COST_PER_QUESTION_USD
    if bound > RUN_LIMIT_USD:
        raise RunCostLimitError(
            f"{n_questions} questions × ${MAX_COST_PER_QUESTION_USD:.2f} = ${bound:.2f} exceeds the "
            f"${RUN_LIMIT_USD:.2f} agent run limit")


class Budget:
    """At most 8 counted tool calls (investigation tools and refused calls), $0.50 per
    question, 120 s per question. After the 8th counted call, only TERMINAL_TOOLS remain."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.deadline = clock() + WALLCLOCK_S
        self._counted = 0

    def time_left(self) -> float:
        return self.deadline - self.clock()

    def _check_wallclock(self) -> None:
        if self.time_left() <= 0:
            raise BudgetExceeded("wallclock", f"the {WALLCLOCK_S:.0f} s per question are used up")

    def before_tool_call(self, tool: str) -> None:
        """Raise BudgetExceeded before a counted call past the cap, or past the wall clock."""
        self._check_wallclock()
        if tool not in TERMINAL_TOOLS and self._counted >= MAX_TOOL_CALLS:
            raise BudgetExceeded("budget", f"{MAX_TOOL_CALLS} tool calls used; only propose_answer "
                                           f"and abstain remain")

    def record_tool_call(self, tool: str, *, refused: bool) -> None:
        if refused or tool not in TERMINAL_TOOLS:
            self._counted += 1

    def before_model_call(self, cost_so_far_usd: float, input_tokens: int) -> None:
        """Raise BudgetExceeded("budget") if cost so far + call_upper_bound_usd(input_tokens)
        exceeds $0.50; BudgetExceeded("wallclock") past 120 s."""
        self._check_wallclock()
        bound = cost_so_far_usd + call_upper_bound_usd(input_tokens)
        if bound > MAX_COST_PER_QUESTION_USD:
            raise BudgetExceeded("budget", f"cost so far plus the next call's bound is ${bound:.4f}, over "
                                           f"${MAX_COST_PER_QUESTION_USD:.2f}")

    @property
    def counted_calls(self) -> int:
        return self._counted

    def is_final_turn(self) -> bool:
        return self._counted >= MAX_TOOL_CALLS

    def allowed_tools(self) -> frozenset[str]:
        """All five tools, or only TERMINAL_TOOLS on the final turn."""
        return TERMINAL_TOOLS if self.is_final_turn() else ALL_TOOLS
