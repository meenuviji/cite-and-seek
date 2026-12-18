"""Budget, checked before every call (contract section 5). Stub."""

import time
from collections.abc import Callable

TERMINAL_TOOLS = frozenset({"propose_answer", "abstain"})


class BudgetExceeded(Exception):
    """Raised before a call that would exceed a limit. `reason` is "budget" or "wallclock"."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason = reason


class RunCostLimitError(Exception):
    """The run's questions × per-question cap exceeds the $25 agent run limit."""


def call_upper_bound_usd(input_tokens: int) -> float:
    """Counted input at the uncached price plus 4096 output tokens at the output price."""
    raise NotImplementedError


def check_run_limit(n_questions: int) -> None:
    """Raise RunCostLimitError if n_questions × $0.50 exceeds $25."""
    raise NotImplementedError


class Budget:
    """At most 8 counted tool calls (investigation tools and refused calls), $0.50 per
    question, 120 s per question. After the 8th counted call, only TERMINAL_TOOLS remain."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        raise NotImplementedError

    def before_tool_call(self, tool: str) -> None:
        """Raise BudgetExceeded before a counted call past the cap, or past the wall clock."""
        raise NotImplementedError

    def record_tool_call(self, tool: str, *, refused: bool) -> None:
        raise NotImplementedError

    def before_model_call(self, cost_so_far_usd: float, input_tokens: int) -> None:
        """Raise BudgetExceeded("budget") if cost so far + call_upper_bound_usd(input_tokens)
        exceeds $0.50; BudgetExceeded("wallclock") past 120 s."""
        raise NotImplementedError

    @property
    def counted_calls(self) -> int:
        raise NotImplementedError

    def is_final_turn(self) -> bool:
        raise NotImplementedError

    def allowed_tools(self) -> frozenset[str]:
        """All five tools, or only TERMINAL_TOOLS on the final turn."""
        raise NotImplementedError
