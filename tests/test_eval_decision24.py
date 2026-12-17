"""Decision 24 keep rule: synthetic results only (no golden content, no reports)."""

import inspect
import json

import pytest

from cite_and_seek.eval import decision24
from cite_and_seek.eval.decision24 import (DECISIONS_PATH, NoDecision, check_inputs, evaluate,
                                           load_rule)
from cite_and_seek.eval.runinfo import sha256_text
from cite_and_seek.generation import PROMPTS

RULE = load_rule()  # the committed decision 24 text
OFFICIAL = RULE["official_run"]
# 36 answerable IDs, including every ID decision 24 names (Q041 is beyond Q036).
ANSWERABLE = [f"Q{n:03d}" for n in range(1, 36)] + ["Q041"]
UNANSWERABLE_N = 6
BASE_FA = RULE["baseline"]["false_abstention"][2]  # 8 IDs, including the 5 targets
BASE_INCORRECT = RULE["baseline"]["judged_incorrect"][2]


def prop(count, n):
    return {"count": count, "n": n, "rate": count / n if n else None, "ci95": [0.0, 1.0]}


def run(run_id, stage, prompt, fa, *, missed=(), fmt=(), invalid=(), uncited=(), errors=(), purpose=None):
    answered = 36 - len(fa) + len(missed)
    config = {"git_commit": run_id, "git_dirty": False, "split": {"seed": 2026},
              "embedding_model": "minilm", "chunk_tokens": 200, "pipeline_k": 5, "k": 5,
              "generation": {"model": "gpt-5.4-mini-2026-03-17", "temperature": 0.0,
                             "system_prompt_sha256": sha256_text(PROMPTS[prompt]),
                             "response_models": ["gpt-5.4-mini-2026-03-17"],
                             "preflight": {"max_prompt_tokens": len(run_id)}},
              "machine": {"chip": run_id}, "versions": {"openai": "3.60.0"}}
    if stage != "run":  # the official baseline predates system_prompt_name
        config["generation"]["system_prompt_name"] = prompt
    if purpose:
        config["purpose"] = purpose
    return {"run_id": run_id, "stage": stage, "split": "tuning", "config": config, "n_questions": 42,
            "errors": {"count": len(errors), "ids": list(errors)},
            "metrics": {"false_abstention": prop(len(fa), 36),
                        "correct_abstention": prop(UNANSWERABLE_N - len(missed), UNANSWERABLE_N),
                        "abstention_format_violation": prop(len(fmt), 42 - answered),
                        "answers_with_invalid_citation": prop(len(invalid), answered),
                        "answers_without_citations": prop(len(uncited), answered)},
            "ids": {"false_abstention": sorted(fa), "missed_abstention": sorted(missed),
                    "format_violation": sorted(fmt), "invalid_citation": sorted(invalid),
                    "without_citations": sorted(uncited)}}


def judge(run_id, source, outcomes):
    groups = {o: [] for o in ("correct", "partial", "incorrect", "abstained", "generation_error", "judge_error")}
    for qid, outcome in outcomes.items():
        groups[outcome].append(qid)
    return {"run_id": run_id, "source_run_id": source, "split": "tuning", "n_answerable": 36,
            "config": {"judge": {"model": "gemini-3.6-flash", "temperature": 0.0, "response": "json_schema",
                                 "system_prompt_sha256": "abc", "inputs": "q"}},
            "ids_by_outcome": {k: sorted(v) for k, v in groups.items()}}


def outcomes(fa, incorrect):
    return {i: "abstained" if i in fa else "incorrect" if i in incorrect else "correct" for i in ANSWERABLE}


def scenario(var_fa=("Q001", "Q011", "Q031"), var_incorrect=BASE_INCORRECT, **variant_kwargs):
    """Baseline as decision 24 states it; a variant that passes every condition unless changed."""
    baseline = run(OFFICIAL, "run", "v02", BASE_FA)
    base_judge = judge("bj", OFFICIAL, outcomes(BASE_FA, BASE_INCORRECT))
    variant = run("var", "relaxed", "v03-relaxed", var_fa, **variant_kwargs)
    var_judge = judge("vj", "var", outcomes(var_fa, var_incorrect))
    noise = run("noise", "noise", "v02", BASE_FA, purpose="noise_control")
    flips = sorted(set(BASE_FA) - set(var_fa))
    labels = {i: "correct" for i in flips}
    manifest = {"baseline_run_id": OFFICIAL, "variant_run_id": "var", "ids": flips}
    return [baseline, base_judge, variant, var_judge, noise], labels, manifest


def decide(runs, labels, manifest):
    check_inputs(RULE, *runs, labels, manifest)
    return evaluate(RULE, *runs, labels)


def failed(result):
    return [name for name, c in result["conditions"].items() if not c["passed"]]


# --- the rule as preregistered ---------------------------------------------------------------

def test_thresholds_parsed_from_decision_24():
    assert RULE["max_false_abstention"] == (5, 36)
    assert RULE["max_judged_incorrect"] == (4, 36)
    assert RULE["min_correct_abstention"] == (5, 6)
    assert RULE["max_rule_violation_questions"] == 1
    assert RULE["official_run"] == "20261210T214118Z-run-c2c0cfb"
    assert RULE["target_subset"] == ["Q015", "Q021", "Q033", "Q034", "Q035"]


def test_all_conditions_pass_keeps_the_variant():
    result = decide(*scenario())
    assert failed(result) == [] and result["verdict"] == "keep v03-relaxed"


def test_condition_1_fails_alone():
    result = decide(*scenario(var_fa=("Q001", "Q011", "Q031", "Q015", "Q021", "Q033")))  # 6/36
    assert failed(result) == ["1_false_abstention"] and result["verdict"] == "v0.2 prompt stays"


def test_condition_2_fails_alone():
    result = decide(*scenario(var_incorrect=(*BASE_INCORRECT, "Q002", "Q004")))  # 5/36
    assert failed(result) == ["2_judged_incorrect"] and result["verdict"] == "v0.2 prompt stays"


def test_condition_3_fails_alone():
    result = decide(*scenario(missed=("U1", "U2")))  # 4/6 correct abstentions
    assert failed(result) == ["3_correct_abstention"] and result["verdict"] == "v0.2 prompt stays"


def test_condition_4_fails_alone():
    result = decide(*scenario(invalid=("Q002",), uncited=("Q004",)))  # 2 questions
    assert failed(result) == ["4_rule_violation_questions"] and result["verdict"] == "v0.2 prompt stays"


def test_boundaries_pass():
    result = decide(*scenario(var_fa=("Q001", "Q011", "Q031", "Q015", "Q021"),         # 5/36
                              var_incorrect=(*BASE_INCORRECT, "Q002"),               # 4/36
                              missed=("U1",),                                        # 5/6
                              fmt=("Q004",), invalid=("Q004",), uncited=("Q004",)))  # 1 question
    assert failed(result) == []


# --- owner override --------------------------------------------------------------------------

def test_owner_label_replaces_judge_on_flipped_ids():
    runs, _, manifest = scenario()  # the judge marked every flipped ID correct
    owner = {i: "correct" for i in manifest["ids"]} | {"Q015": "incorrect", "Q021": "incorrect"}
    result = decide(runs, owner, manifest)
    assert result["conditions"]["2_judged_incorrect"]["count"] == 5  # 3 + 2 overridden
    assert failed(result) == ["2_judged_incorrect"]


def test_owner_correct_overrides_judge_incorrect_and_partial_is_kept():
    runs, _, manifest = scenario(var_incorrect=(*BASE_INCORRECT, "Q015"))
    owner = {i: "correct" for i in manifest["ids"]} | {"Q021": "partial"}
    result = decide(runs, owner, manifest)
    assert result["conditions"]["2_judged_incorrect"]["ids"] == BASE_INCORRECT  # Q015 rescued by owner
    assert result["target_subset_by_outcome"]["partial"] == ["Q021"]


# --- refusals --------------------------------------------------------------------------------

@pytest.mark.parametrize("change, message", [
    (lambda r, l, m: r[0].update(run_id="other-run"), "not decision 24's official run"),
    (lambda r, l, m: r[2].update(stage="run"), "not a v03-relaxed run"),
    (lambda r, l, m: r[4]["config"].pop("purpose"), "not a v02 noise-control rerun"),
    (lambda r, l, m: r[2]["config"]["generation"].update(temperature=0.2), "more than the prompt"),
    (lambda r, l, m: r[4]["config"]["versions"].update(openai="3.61.0"), "more than the prompt"),
    (lambda r, l, m: r[2]["config"]["generation"].update(response_models=["gpt-5.4-mini-2027"]),
     "more than the prompt"),
    (lambda r, l, m: r[3].update(source_run_id="elsewhere"), "did not judge"),
    (lambda r, l, m: r[3]["config"]["judge"].update(system_prompt_sha256="new"), "different judges"),
    (lambda r, l, m: r[1]["ids_by_outcome"]["incorrect"].remove("Q003"), "stated baselines"),
    (lambda r, l, m: m.update(variant_run_id="other"), "manifest names different runs"),
    (lambda r, l, m: l.pop("Q015"), "do not cover exactly the flipped IDs"),
])
def test_refuses_inputs_decision_24_does_not_allow(change, message):
    runs, labels, manifest = scenario()
    change(runs, labels, manifest)
    with pytest.raises(NoDecision, match=message):
        decide(runs, labels, manifest)


def test_generation_error_refuses_with_the_only_allowed_remedy():
    runs, labels, manifest = scenario(errors=("Q002",))
    with pytest.raises(NoDecision) as caught:
        decide(runs, labels, manifest)
    message = str(caught.value)
    assert message.startswith("no decision") and "['Q002']" in message
    assert "regenerating these question IDs alone, with identical configuration, before owner grading" in message
    assert "never a full rerun" in message


def test_unlabeled_judge_error_refuses_with_the_only_allowed_remedy():
    runs, labels, manifest = scenario()
    runs[3]["ids_by_outcome"]["correct"].remove("Q002")
    runs[3]["ids_by_outcome"]["judge_error"].append("Q002")
    with pytest.raises(NoDecision) as caught:
        decide(runs, labels, manifest)
    assert "['Q002']" in str(caught.value) and "`eval judge --resume vj`" in str(caught.value)


def test_judge_error_on_an_owner_labeled_id_is_covered_by_the_owner():
    runs, labels, manifest = scenario()
    runs[3]["ids_by_outcome"]["correct"].remove("Q015")
    runs[3]["ids_by_outcome"]["judge_error"].append("Q015")
    assert decide(runs, labels, manifest)["verdict"] == "keep v03-relaxed"


DECISION_24_EDITS = [
    ("1. False abstentions are 5/36 or fewer.", "1. False abstentions are 6/36 or fewer."),
    ("At most 1 question has", "At most 2 question has"),
    ("Baseline 8/36 (Q001,", "Baseline 7/36 (Q001,"),
    ("Target subset, the false abstentions with a correct file in the top 5: Q015,",
     "Target subset, the false abstentions with a correct file in the top 5: Q016,"),
    ("## 24. v0.3 preregistration: abstention-prompt experiment", "## 24. v0.3 preregistration"),
]


@pytest.mark.parametrize("old, new", DECISION_24_EDITS)
def test_refuses_if_decision_24_text_is_missing_or_changed(tmp_path, old, new):
    text = DECISIONS_PATH.read_text(encoding="utf-8")
    assert text.count(old) == 1
    edited = tmp_path / "decisions.md"
    edited.write_text(text.replace(old, new), encoding="utf-8")
    with pytest.raises(NoDecision):
        load_rule(edited)


# --- reporting -------------------------------------------------------------------------------

def test_paired_counts_and_target_subset():
    result = decide(*scenario(var_fa=("Q001", "Q011", "Q031", "Q033", "Q002")))
    fa = result["paired"]["false_abstention_variant_minus_baseline"]
    assert fa["first_only_ids"] == ["Q002"]                           # new false abstention
    assert fa["second_only_ids"] == ["Q015", "Q021", "Q034", "Q035"]  # recovered
    assert fa["difference"]["counts"] == {"both": 4, "only_first": 1, "only_second": 4, "neither": 27}
    assert result["target_subset_by_outcome"] == {"abstained": ["Q033"],
                                                  "correct": ["Q015", "Q021", "Q034", "Q035"]}


def test_noise_flips_are_rule_based_and_not_decisive():
    runs, labels, manifest = scenario()
    runs[4] = run("noise", "noise", "v02", [*BASE_FA[1:], "Q002"], uncited=("Q005",), purpose="noise_control")
    result = decide(runs, labels, manifest)
    flips = result["noise_control"]["rule_based_flips_vs_official"]
    assert flips["abstained_only_in_noise"] == ["Q002"] and flips["abstained_only_in_official"] == ["Q001"]
    assert flips["without_citations_changed"] == ["Q005"]
    assert result["noise_control"]["part_of_keep_rule"] is False and result["verdict"] == "keep v03-relaxed"


def test_end_to_end_writes_ids_and_counts_only(tmp_path, monkeypatch, capsys):
    runs, labels, manifest = scenario()
    results, reports = tmp_path / "results", tmp_path / "reports" / "runs"
    results.mkdir()
    for payload in runs:
        (results / f"{payload['run_id']}.json").write_text(json.dumps(payload), encoding="utf-8")
    grades = reports.parent / "owner_grades" / "var"
    grades.mkdir(parents=True)
    (grades / "owner_labels.jsonl").write_text(
        "".join(json.dumps({"id": i, "owner_label": lab}) + "\n" for i, lab in labels.items()), encoding="utf-8")
    (grades / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    # Answer text the report must never read.
    (reports / "var").mkdir(parents=True)
    (reports / "var" / "answers.jsonl").write_text(json.dumps({"id": "Q015", "text": "SENTINEL"}),
                                                   encoding="utf-8")
    written = {}
    monkeypatch.setattr(decision24, "RESULTS_DIR", results)
    monkeypatch.setattr("cite_and_seek.eval.owner_grade.REPORTS_DIR", reports)
    monkeypatch.setattr(decision24, "require_clean_tree", lambda: "abc")
    monkeypatch.setattr(decision24, "new_run_id", lambda stage: "d24")
    monkeypatch.setattr(decision24, "write_results", lambda run_id, payload: written.update(payload) or run_id)
    decision24.run_decision24(OFFICIAL, "bj", "var", "vj", "noise")
    out = capsys.readouterr().out
    assert "VERDICT: keep v03-relaxed" in out
    assert "SENTINEL" not in out and "SENTINEL" not in json.dumps(written)
    assert written["inputs"]["noise"] == "noise"
    assert written["rule"]["pinned_text_sha256"] == RULE["pinned_text_sha256"]


def test_missing_owner_labels_refuse(tmp_path, monkeypatch):
    monkeypatch.setattr("cite_and_seek.eval.owner_grade.REPORTS_DIR", tmp_path / "reports" / "runs")
    with pytest.raises(NoDecision, match="no final owner labels"):
        decision24.load_owner("var")


def test_module_never_reads_answers_or_judge_reasons():
    source = inspect.getsource(decision24)
    for needle in ("answers.jsonl", "judgments", "load_golden", '["reason"]', '"text"'):
        assert needle not in source
