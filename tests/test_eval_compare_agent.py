"""`eval compare-agent` (decision 26 and its 2026-12-18 amendment): synthetic results only."""

import hashlib
import json
import sys
from types import SimpleNamespace

import pytest

from cite_and_seek import cli
from cite_and_seek.eval import agent_grade, calibrate, compare_agent, prose_review
from cite_and_seek.eval.stats import proportion
from cite_and_seek.generation import OPENAI_MODEL_ID, PROMPTS

V02 = hashlib.sha256(PROMPTS["v02"].encode("utf-8")).hexdigest()
JUDGE = {"model": "gemini-3.6-flash", "temperature": 0.0, "response": "json_schema", "system_prompt_sha256": "j",
         "inputs": "question, ground_truth_answer, expected_facts, candidate"}
# Held-out: decision 26's stated baseline IDs, plus two RAG abstentions to make 9 answerable.
STATED_CORRECT = ["Q014", "Q025", "Q026", "Q030", "Q045"]
ANSWERABLE = ["Q005", "Q006", "Q007", "Q008", *STATED_CORRECT]
UNANSWERABLE = ["Q050", "Q051"]
SUBCLAIM_IDS = ["Q009", "Q015", "Q021", "Q033", "Q034"]
B, BJ, V, VJ, T = "base-run", "base-judge", "agent-run", "agent-judge", "tuning-agent"


def judge(run_id, source, split, by_outcome):
    full = {o: sorted(by_outcome.get(o, [])) for o in
            ("correct", "partial", "incorrect", "abstained", "generation_error", "judge_error")}
    return {"run_id": run_id, "stage": "judge", "source_run_id": source, "split": split,
            "config": {"judge": dict(JUDGE)}, "n_answerable": sum(len(v) for v in full.values()),
            "ids_by_outcome": full}


def rag(split="held_out", answerable=ANSWERABLE, abstained=("Q007", "Q008"), ca=(2, 2)):
    return {"run_id": B, "stage": "run", "split": split, "n_questions": len(answerable) + ca[1],
            "config": {"generation": {"model": OPENAI_MODEL_ID, "system_prompt_sha256": V02}},
            "errors": {"count": 0, "ids": []},
            "metrics": {"correct_abstention": proportion(*ca)},
            "ids": {"false_abstention": sorted(abstained), "missed_abstention": []},
            "usage": {"cost_usd": 0.011}, "latency_s": {"mean": 1.0, "median": 1.0, "p90": 1.5, "scope": "gen"}}


def agent_payload(outcome: dict[str, str], unanswerable: dict[str, str], split="held_out", run_id=V,
                  regenerated=()):
    """outcome: answerable ID -> correct/partial/incorrect/abstained/halted:<reason>;
    unanswerable: ID -> abstained/answered/halted:<reason>."""
    every = {**outcome, **unanswerable}
    halted: dict[str, list[str]] = {}
    for qid, o in every.items():
        if o.startswith("halted:"):
            halted.setdefault(o.split(":")[1], []).append(qid)
    per_q = [{"id": qid, "answerable": qid in outcome, "state": o.split(":")[0], "steps": 3,
              "tool_calls": {"semantic_search": 1, "read_file": 1, "propose_answer": 1}, "refusals": 0,
              "cost_usd": 0.01, "latency_s": 2.0} for qid, o in sorted(every.items())]
    ca = sum(o == "abstained" for o in unanswerable.values())
    payload = {"run_id": run_id, "stage": "agent", "split": split, "n_questions": len(every),
               "config": {"generation": {"model": OPENAI_MODEL_ID, "system": "agent"}},
               "errors": {"count": 0, "ids": []},
               "halted": {"count": sum(map(len, halted.values())), "by_reason": {k: sorted(v) for k, v in halted.items()}},
               "metrics": {"correct_abstention": proportion(ca, len(unanswerable)),
                           "citation_validity": {**proportion(4, 4), "method": "validator"}},
               "ids": {"false_abstention": sorted(i for i, o in outcome.items() if o == "abstained"),
                       "missed_abstention": sorted(i for i, o in unanswerable.items() if o != "abstained")},
               "per_question": per_q, "usage": {"cost_usd": 0.01 * len(every)},
               "latency_s": {"mean": 2.0, "median": 2.0, "p90": 2.0, "scope": "loop"}}
    if regenerated:
        payload["regenerations"] = [{"ids": list(regenerated), "still_errored": []}]
    return payload


def agent_judge(outcome: dict[str, str], run_id=VJ, source=V, split="held_out"):
    by: dict[str, list[str]] = {}
    for qid, o in outcome.items():
        by.setdefault("generation_error" if o.startswith("halted:") else o, []).append(qid)
    return judge(run_id, source, split, by)


def outcome_with(correct=(), incorrect=(), halted=()):
    """Every other answerable ID is abstained."""
    out = {i: "abstained" for i in ANSWERABLE}
    out.update({i: "correct" for i in correct})
    out.update({i: "incorrect" for i in incorrect})
    out.update({i: "halted:budget" for i in halted})
    return out


def subclaim_row(qid, state, read=(), grep=(), search=(), grep_calls=0):
    return {"id": qid, "state": state, "halt_reason": "budget" if state == "halted" else None,
            "files_read": list(read), "files_grep_hit": list(grep), "files_search_hit": list(search),
            "tool_calls": {"grep": grep_calls} if grep_calls else {}}


SUBCLAIM_ROWS = [
    subclaim_row("Q009", "answered", read=["code/services/order_service.py"]),
    subclaim_row("Q015", "answered", grep_calls=2, grep=["code/models.py"]),
    subclaim_row("Q021", "answered", search=["code/auth_utils.py"]),  # surfaced by a search chunk only
    subclaim_row("Q033", "halted", read=["code/services/order_service.py"]),
    subclaim_row("Q034", "abstained", grep=["code/services/order_service.py"]),
]
OWNER = {"Q009": ("correct", "subclaim"), "Q015": ("partial", "subclaim"), "Q021": ("correct", "random"),
         "Q100": ("correct", "random"), "Q101": ("incorrect", "random")}


@pytest.fixture
def cmp(tmp_path, monkeypatch):
    results, reports = tmp_path / "results", tmp_path / "reports" / "runs"
    results.mkdir()
    reports.mkdir(parents=True)
    state = SimpleNamespace(results=results, reports=reports, written={}, monkeypatch=monkeypatch,
                            calibration=tmp_path / "reports" / "calibration")
    for module, name, value in (
        (compare_agent, "RESULTS_DIR", results), (compare_agent, "REPORTS_DIR", reports),
        (compare_agent, "require_clean_tree", lambda: "commit7"),
        (compare_agent, "new_run_id", lambda stage: f"run-{stage}"),
        (compare_agent, "write_results", lambda run_id, p: state.written.setdefault("p", p) and run_id),
        (prose_review, "REPORTS_DIR", reports), (calibrate, "CALIBRATION_DIR", state.calibration),
    ):
        monkeypatch.setattr(module, name, value)
    return state


def put(state, payload):
    (state.results / f"{payload['run_id']}.json").write_text(json.dumps(payload))


def put_subclaim_run(state, run_id=T, split="tuning", complete=True, labels=OWNER, extra_rows=()):
    put(state, {"run_id": run_id, "stage": "agent", "split": split})
    (state.reports / run_id).mkdir(exist_ok=True)
    (state.reports / run_id / "answers.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in [*SUBCLAIM_ROWS, *extra_rows]))
    directory = state.calibration / run_id
    directory.mkdir(parents=True)
    (directory / "owner_labels.jsonl").write_text("".join(
        json.dumps({"id": i, "owner_label": label, "part": part}) + "\n" for i, (label, part) in labels.items()))
    (directory / "manifest.json").write_text(json.dumps({"complete": complete}))


def put_prose(state, rag_ids=(), agent_ids=(), runs=(B, V)):
    directory = state.reports.parent / "prose_review" / V
    directory.mkdir(parents=True)
    items = [("rag", i) for i in ANSWERABLE] + [("agent", i) for i in ANSWERABLE]
    key_map = {f"P{n:02d}": {"arm": arm, "run_id": B if arm == "rag" else V, "id": qid}
               for n, (arm, qid) in enumerate(items, start=1)}
    flagged = {("rag", i) for i in rag_ids} | {("agent", i) for i in agent_ids}
    (directory / "key_map.json").write_text(json.dumps(key_map))
    (directory / "manifest.json").write_text(json.dumps({"rag_run_id": runs[0], "agent_run_id": runs[1]}))
    (directory / "labels.jsonl").write_text("".join(
        json.dumps({"key": k, "prose_refusal": (v["arm"], v["id"]) in flagged}) + "\n" for k, v in key_map.items()))


def held_out(state, outcome, unanswerable=None, rag_prose=(), agent_prose=(), **agent_kw):
    unanswerable = unanswerable or {i: "abstained" for i in UNANSWERABLE}
    put(state, rag())
    put(state, judge(BJ, B, "held_out", {"correct": STATED_CORRECT, "incorrect": ["Q005", "Q006"],
                                          "abstained": ["Q007", "Q008"]}))
    put(state, agent_payload(outcome, unanswerable, **agent_kw))
    put(state, agent_judge(outcome))
    put_prose(state, rag_prose, agent_prose)
    put_subclaim_run(state)


def report(state, tuning_agent=T) -> dict:
    compare_agent.run_compare_agent(B, BJ, V, VJ, tuning_agent)
    return state.written["p"]


def no_report(state, match, tuning_agent=T):
    with pytest.raises(SystemExit, match=match):
        compare_agent.run_compare_agent(B, BJ, V, VJ, tuning_agent)
    assert state.written == {}


# --- the rule comes from decision 26's text ------------------------------------------------

def test_rule_is_parsed_from_decision_26_and_its_amendment():
    rule = compare_agent.load_rule()
    assert rule["baseline_correct"] == (5, 9, STATED_CORRECT)
    assert rule["baseline_incorrect"] == (2, 9, ["Q005", "Q006"]) and rule["incorrect_limit"] == (3, 9)
    assert rule["baseline_correct_abstention"] == (2, 2) and rule["abstention_floor"] == (1, 2)
    assert (rule["supported_min_gain"], rule["inconclusive_gains"]) == (3, [1, 2])
    assert rule["subclaim_a"] == {"Q009": "app/services/order_service.py", "Q033": "app/services/order_service.py",
                                  "Q034": "app/services/order_service.py", "Q021": "app/auth_utils.py"}
    assert rule["subclaim_b"] == "Q015"
    assert rule["noise_floor"].endswith("Held-out differences of 1 to 2 questions are therefore within noise and "
                                        "are reported as such.")


@pytest.mark.parametrize("old, new", [
    ("a gain of at least 3, and both guards hold", "a gain of at least 2, and both guards hold"),
    ("so the limit is 3/9", "so the limit is 4/9"),
    ("cannot establish: Q015.", "cannot establish: Q016."),
])
def test_refuses_if_any_parsed_line_of_decision_26_changed(cmp, tmp_path, old, new):
    held_out(cmp, outcome_with(correct=STATED_CORRECT))
    edited = tmp_path / "decisions.md"
    text = agent_grade.DECISIONS_PATH.read_text(encoding="utf-8")
    assert text.count(old) == 1
    edited.write_text(text.replace(old, new), encoding="utf-8")
    cmp.monkeypatch.setattr(agent_grade, "DECISIONS_PATH", edited)
    no_report(cmp, "decision 26 text")


# --- verdict tiers on the paired gain ---------------------------------------------------------

@pytest.mark.parametrize("extra, verdict", [
    ([], "not supported"),  # gain 0
    (["Q007"], "inconclusive"),  # gain 1
    (["Q007", "Q008"], "inconclusive"),  # gain 2
    (["Q007", "Q008", "Q005"], "supported"),  # gain 3: 8/9
])
def test_verdict_tiers_follow_the_paired_gain(cmp, extra, verdict):
    held_out(cmp, outcome_with(correct=[*STATED_CORRECT, *extra]))
    p = report(cmp)
    assert p["gain"]["gain"] == len(extra) and p["verdict"] == verdict


def test_supported_gain_with_a_failed_abstention_guard_is_not_supported(cmp):
    held_out(cmp, outcome_with(correct=[*STATED_CORRECT, "Q007", "Q008", "Q005"]),
             unanswerable={"Q050": "answered", "Q051": "halted:budget"})
    p = report(cmp)
    assert p["guards"]["correct_abstention"] == {**p["guards"]["correct_abstention"], "count": 0, "passed": False}
    assert p["verdict"] == "not supported"


def test_a_halted_unanswerable_run_is_not_a_correct_abstention(cmp):
    held_out(cmp, outcome_with(correct=STATED_CORRECT), unanswerable={"Q050": "abstained", "Q051": "halted:wallclock"})
    p = report(cmp)
    assert (p["guards"]["correct_abstention"]["count"], p["guards"]["correct_abstention"]["passed"]) == (1, True)


def test_incorrect_guard_counts_judge_incorrect_only_never_halts(cmp):
    held_out(cmp, outcome_with(correct=STATED_CORRECT, halted=["Q005", "Q006", "Q007", "Q008"]))
    p = report(cmp)
    assert (p["guards"]["incorrect"]["count"], p["guards"]["incorrect"]["passed"]) == (0, True)
    assert p["agent_outcomes_answerable"]["halted:budget"] == ["Q005", "Q006", "Q007", "Q008"]
    assert p["halted"]["by_reason"] == {"budget": ["Q005", "Q006", "Q007", "Q008"]}


def test_incorrect_guard_fails_above_the_limit_even_with_a_gain(cmp):
    # RAG loses two correct answers to prose refusals (recomputed 3/9); the agent gains 2 but has 4 incorrect.
    held_out(cmp, outcome_with(correct=STATED_CORRECT, incorrect=["Q005", "Q006", "Q007", "Q008"]),
             rag_prose=["Q014", "Q025"])
    p = report(cmp)
    assert p["gain"]["gain"] == 2
    assert (p["guards"]["incorrect"]["count"], p["guards"]["incorrect"]["passed"]) == (4, False)
    assert p["verdict"] == "not supported"


# --- prose refusals in both arms --------------------------------------------------------------

def test_prose_refusals_are_never_correct_in_either_arm_and_the_baseline_is_recomputed(cmp):
    held_out(cmp, outcome_with(correct=[*STATED_CORRECT, "Q007"]), rag_prose=["Q014"], agent_prose=["Q007"])
    p = report(cmp)
    assert p["baseline"]["stated"] == {"correct": 5, "n": 9, "ids": STATED_CORRECT}
    assert p["baseline"]["recomputed_under_prose_rule"]["correct"] == 4
    assert p["baseline"]["recomputed_under_prose_rule"]["prose_refusals_removed"] == ["Q014"]
    assert (p["gain"]["agent_correct"], p["gain"]["rag_correct_recomputed"], p["gain"]["gain"]) == (5, 4, 1)
    listed = p["false_abstentions_and_prose_refusals"]
    assert listed["prose_refusals"]["agent"] == ["Q007"] and listed["prose_refusals"]["rag"] == ["Q014"]
    assert listed["rag_false_abstention"] == ["Q007", "Q008"]


def test_paired_counts_name_the_questions_each_way(cmp):
    held_out(cmp, outcome_with(correct=["Q014", "Q025", "Q026", "Q030", "Q007", "Q008"]))
    d = report(cmp)["paired"]["correct_agent_minus_rag"]
    assert (d["first_only_ids"], d["second_only_ids"]) == (["Q007", "Q008"], ["Q045"])
    assert d["difference"]["difference"] == pytest.approx(1 / 9)


# --- reported numbers ---------------------------------------------------------------------------

def test_cost_latency_steps_tools_and_regenerated_api_errors_are_reported(cmp):
    held_out(cmp, outcome_with(correct=STATED_CORRECT), regenerated=["Q006"])
    p = report(cmp)
    assert p["cost_usd"]["agent"] == {"total": 0.11, "per_question": 0.01, "per_correct_answer": 0.022}
    assert p["cost_usd"]["rag"]["per_correct_answer"] == pytest.approx(0.0022)
    assert p["latency_s"]["agent"]["per_correct_answer"] == pytest.approx(22 / 5)
    assert p["steps"]["by_question"]["Q014"] == 3 and p["steps"]["median"] == 3
    assert p["tool_choice"]["totals"] == {"propose_answer": 11, "read_file": 11, "semantic_search": 11}
    assert p["halted"]["api_error_regenerated_ids"] == ["Q006"]
    assert p["noise_floor"].startswith("In decision 24's noise control")


def test_subclaim_table_says_which_tool_touched_the_deciding_file(cmp):
    held_out(cmp, outcome_with(correct=STATED_CORRECT))
    table = report(cmp)["subclaims"]
    assert table["source_run_id"] == T and table["label"].startswith("optimistic")
    s = table["by_id"]
    assert (s["Q009"]["read_file_on_deciding_file"], s["Q009"]["owner_label"], s["Q009"]["recovered"]) == \
        (True, "correct", True)
    # A recovery through a search chunk is not credited to read_file.
    assert (s["Q021"]["read_file_on_deciding_file"], s["Q021"]["search_chunk_from_deciding_file"]) == (False, True)
    assert (s["Q015"]["grep_called"], s["Q015"]["grep_calls"], s["Q015"]["recovered"]) == (True, 2, False)
    assert (s["Q033"]["state"], s["Q033"]["owner_label"], s["Q033"]["recovered"]) == ("halted", None, False)
    assert (s["Q034"]["grep_hit_in_deciding_file"], s["Q034"]["recovered"]) == (True, False)


# --- refusals ---------------------------------------------------------------------------------

def edit(state, run_id, change):
    path = state.results / f"{run_id}.json"
    payload = json.loads(path.read_text())
    change(payload)
    path.write_text(json.dumps(payload))


def test_refuses_while_api_errors_remain(cmp):
    held_out(cmp, outcome_with(correct=STATED_CORRECT))
    edit(cmp, V, lambda p: p.update(errors={"count": 1, "ids": ["Q007"]}))
    no_report(cmp, "--regenerate-errors agent-run")


@pytest.mark.parametrize("run_id", [BJ, VJ])
def test_refuses_while_judge_errors_remain(cmp, run_id):
    held_out(cmp, outcome_with(correct=STATED_CORRECT))
    edit(cmp, run_id, lambda p: p["ids_by_outcome"].update(judge_error=["Q007"]))
    no_report(cmp, f"eval judge --resume {run_id}")


def test_refuses_a_baseline_that_does_not_match_the_stated_numbers(cmp):
    held_out(cmp, outcome_with(correct=STATED_CORRECT))
    edit(cmp, BJ, lambda p: p["ids_by_outcome"].update(correct=STATED_CORRECT[:4], partial=["Q045"]))
    no_report(cmp, "stated baseline")


def test_refuses_a_baseline_on_another_prompt(cmp):
    held_out(cmp, outcome_with(correct=STATED_CORRECT))
    edit(cmp, B, lambda p: p["config"]["generation"].update(system_prompt_sha256="other"))
    no_report(cmp, "not a frozen v1.0 RAG run")


def test_refuses_different_judges(cmp):
    held_out(cmp, outcome_with(correct=STATED_CORRECT))
    edit(cmp, VJ, lambda p: p["config"]["judge"].update(model="other"))
    no_report(cmp, "different judges")


def test_refuses_without_a_final_prose_review(cmp):
    held_out(cmp, outcome_with(correct=STATED_CORRECT))
    (cmp.reports.parent / "prose_review" / V / "labels.jsonl").unlink()
    no_report(cmp, "no final prose-refusal review")


def test_refuses_held_out_mode_without_the_tuning_agent_run(cmp):
    held_out(cmp, outcome_with(correct=STATED_CORRECT))
    no_report(cmp, "--tuning-agent", tuning_agent=None)


def test_refuses_held_out_mode_before_the_owner_check_is_complete(cmp):
    held_out(cmp, outcome_with(correct=STATED_CORRECT))
    (cmp.calibration / T / "manifest.json").write_text(json.dumps({"complete": False}))
    no_report(cmp, "owner check on tuning-agent is not complete")


def test_refuses_a_subclaim_run_without_every_subclaim_id(cmp):
    held_out(cmp, outcome_with(correct=STATED_CORRECT))
    path = cmp.reports / T / "answers.jsonl"
    path.write_text("".join(line + "\n" for line in path.read_text().splitlines()[:-1]))
    no_report(cmp, r"has no answers for \['Q034'\]")


def test_refuses_runs_on_different_splits(cmp):
    held_out(cmp, outcome_with(correct=STATED_CORRECT))
    edit(cmp, V, lambda p: p.update(split="tuning"))
    no_report(cmp, "different splits")


# --- tuning mode ------------------------------------------------------------------------------

def test_tuning_mode_reports_without_verdict_or_prose_review_and_splits_agreement(cmp):
    answerable = ["Q100", "Q101", "Q021", "Q009", "Q015", "Q033", "Q034"]
    outcome = {"Q100": "correct", "Q101": "correct", "Q021": "correct", "Q009": "partial", "Q015": "partial",
               "Q033": "halted:budget", "Q034": "abstained"}
    put(cmp, rag(split="tuning", answerable=answerable, abstained=("Q033", "Q034", "Q015"), ca=(1, 1)))
    put(cmp, judge(BJ, B, "tuning", {"correct": ["Q100"], "incorrect": ["Q101"], "partial": ["Q021", "Q009"],
                                       "abstained": ["Q015", "Q033", "Q034"]}))
    put(cmp, agent_payload(outcome, {"Q050": "abstained"}, split="tuning"))
    put(cmp, agent_judge(outcome, split="tuning"))
    put_subclaim_run(cmp, run_id=V, split="tuning")  # the variant itself is the sub-claim run
    put(cmp, agent_payload(outcome, {"Q050": "abstained"}, split="tuning"))  # restore the full payload
    p = report(cmp, tuning_agent=None)
    assert p["verdict"].startswith("not applicable")
    assert p["false_abstentions_and_prose_refusals"]["prose_refusals"].startswith("not reviewed")
    assert p["baseline"]["stated"] is None and p["subclaims"]["source_run_id"] == V
    # Owner Q101 incorrect vs judge correct; owner Q009 correct vs judge partial.
    agreement = p["owner_agreement"]
    assert (agreement["random"]["agreement"]["count"], agreement["random"]["agreement"]["n"]) == (2, 3)
    assert agreement["random"]["disagreement_ids"] == ["Q101"]
    assert (agreement["subclaim"]["agreement"]["count"], agreement["subclaim"]["agreement"]["n"]) == (1, 2)
    assert p["guards"]["incorrect"]["threshold"] == "<= 2"  # information only: tuning baseline 1 + 1


def test_tuning_mode_reports_subclaims_ungraded_before_the_owner_check(cmp):
    answerable = SUBCLAIM_IDS
    outcome = {i: "abstained" for i in answerable}
    put(cmp, rag(split="tuning", answerable=answerable, abstained=answerable, ca=(1, 1)))
    put(cmp, judge(BJ, B, "tuning", {"abstained": answerable}))
    put_subclaim_run(cmp, run_id=V, split="tuning", complete=False)
    put(cmp, agent_payload(outcome, {"Q050": "abstained"}, split="tuning"))
    put(cmp, agent_judge(outcome, split="tuning"))
    p = report(cmp, tuning_agent=None)
    assert all(s["owner_label"] is None and s["recovered"] is None for s in p["subclaims"]["by_id"].values())
    assert p["owner_agreement"] is None


def test_cli_dispatches_compare_agent(monkeypatch):
    seen = []
    monkeypatch.setattr(compare_agent, "run_compare_agent", lambda *a: seen.append(a))
    monkeypatch.setattr(sys, "argv", ["cite-and-seek", "eval", "compare-agent", "--baseline", B, "--baseline-judge", BJ,
                                      "--variant", V, "--variant-judge", VJ, "--tuning-agent", T])
    cli.main()
    assert seen == [(B, BJ, V, VJ, T)]
