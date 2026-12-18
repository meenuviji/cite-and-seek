"""Budget (contract section 5): every limit checked before the call; the restricted final turn."""

import pytest

from cite_and_seek.agent.budget import (Budget, BudgetExceeded, RunCostLimitError, call_upper_bound_usd,
                                        check_run_limit)

ALL_TOOLS = {"semantic_search", "grep", "read_file", "propose_answer", "abstain"}
TERMINAL = {"propose_answer", "abstain"}


def used(budget: Budget, n: int, tool: str = "grep", refused: bool = False) -> Budget:
    for _ in range(n):
        budget.before_tool_call(tool)
        budget.record_tool_call(tool, refused=refused)
    return budget


# Tool-call cap

def test_eight_counted_calls_are_allowed_and_the_ninth_is_refused_before_the_call(clock):
    budget = used(Budget(clock=clock), 8)
    assert budget.counted_calls == 8
    with pytest.raises(BudgetExceeded) as excinfo:
        budget.before_tool_call("read_file")
    assert excinfo.value.reason == "budget"
    assert budget.counted_calls == 8


@pytest.mark.parametrize("tool", ["semantic_search", "grep", "read_file"])
def test_each_investigation_tool_counts(clock, tool):
    assert used(Budget(clock=clock), 1, tool).counted_calls == 1


@pytest.mark.parametrize("tool", sorted(TERMINAL))
def test_terminal_tools_do_not_count(clock, tool):
    assert used(Budget(clock=clock), 3, tool).counted_calls == 0


def test_refused_calls_count(clock):
    assert used(Budget(clock=clock), 2, "write_file", refused=True).counted_calls == 2


def test_terminal_tools_stay_callable_after_the_cap(clock):
    budget = used(Budget(clock=clock), 8)
    budget.before_tool_call("propose_answer")
    budget.before_tool_call("abstain")


# Final turn

def test_all_five_tools_are_offered_before_the_final_turn(clock):
    budget = used(Budget(clock=clock), 7)
    assert not budget.is_final_turn()
    assert budget.allowed_tools() == ALL_TOOLS


def test_final_turn_after_the_eighth_counted_call_offers_only_propose_answer_and_abstain(clock):
    budget = used(Budget(clock=clock), 8)
    assert budget.is_final_turn()
    assert budget.allowed_tools() == TERMINAL


# Cost cap

def test_call_upper_bound_is_uncached_input_plus_4096_output_tokens():
    assert call_upper_bound_usd(1000) == pytest.approx((1000 * 0.75 + 4096 * 4.50) / 1e6)


def test_model_call_is_refused_before_it_is_made_when_the_bound_would_pass_50_cents(clock):
    budget = Budget(clock=clock)
    budget.before_model_call(0.40, 1000)
    with pytest.raises(BudgetExceeded) as excinfo:
        budget.before_model_call(0.49, 1000)  # 0.49 + 0.0192 > 0.50
    assert excinfo.value.reason == "budget"


def test_model_call_just_under_the_cap_is_allowed(clock):
    Budget(clock=clock).before_model_call(0.50 - call_upper_bound_usd(1000) - 1e-9, 1000)


# Wall clock

def test_calls_are_refused_after_120_seconds(clock):
    budget = Budget(clock=clock)
    clock.now = 119.0
    budget.before_tool_call("grep")
    budget.before_model_call(0.0, 1000)
    clock.now = 120.5
    for check in (lambda: budget.before_tool_call("grep"), lambda: budget.before_model_call(0.0, 1000),
                  lambda: budget.before_tool_call("abstain")):
        with pytest.raises(BudgetExceeded) as excinfo:
            check()
        assert excinfo.value.reason == "wallclock"


# Run limit

def test_run_of_50_questions_fits_the_25_dollar_limit():
    check_run_limit(50)


def test_run_of_51_questions_is_refused_before_any_question():
    with pytest.raises(RunCostLimitError):
        check_run_limit(51)
