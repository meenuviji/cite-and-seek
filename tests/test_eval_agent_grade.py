"""Decision 26 owner check (`eval agent-grade`): sample, sub-claim additions, blinding, resume. Synthetic only."""

import json
import sys
from types import SimpleNamespace

import pytest

from cite_and_seek import cli
from cite_and_seek.eval import agent_grade, calibrate, owner_grade
from cite_and_seek.eval.calibrate import sample_order
from cite_and_seek.eval.golden import GoldenQuestion

RUN = "20261220T000000Z-agent-abc1234"
SUBCLAIMS = ["Q009", "Q015", "Q021", "Q033", "Q034"]


def question(qid, answerable=True):
    return GoldenQuestion(id=qid, question=f"question {qid}", category="c", difficulty="d",
                          answerable=answerable, expected_sources=(), source_type="code",
                          expected_facts=("fact",), ground_truth_answer="reference")


ANSWERABLE = [f"Q{n:03d}" for n in range(1, 35)]
GOLDEN = [question(i) for i in ANSWERABLE] + [question("Q040", False), question("Q041", False)]
ABSTAINED = {"Q002", "Q015", "Q041"}
HALTED = {"Q033"}
ELIGIBLE = sorted(set(ANSWERABLE) - ABSTAINED - HALTED)


def row(qid):
    if qid in HALTED:
        return {"id": qid, "error": "halted: budget", "abstained": False, "text": None, "state": "halted"}
    if qid in ABSTAINED:
        return {"id": qid, "error": None, "abstained": True, "text": None, "state": "abstained"}
    return {"id": qid, "error": None, "abstained": False, "text": f"answer {qid}", "state": "answered"}


class Owner:
    """Answers each prompt from a rule: key_for(qid, header, attempt) -> key."""

    def __init__(self, key_for=lambda qid, header, attempt: "c"):
        self.key_for, self.shown, self.prompts = key_for, [], 0
        self.current, self.attempt = None, 0

    def show(self, q, answer, header):
        self.shown.append((q.id, header))
        self.current, self.attempt = (q.id, header), 0

    def input(self, prompt):
        self.prompts += 1
        self.attempt += 1
        return self.key_for(*self.current, self.attempt)


@pytest.fixture
def grading(tmp_path, monkeypatch):
    results, reports = tmp_path / "results", tmp_path / "reports" / "runs"
    results.mkdir()
    (reports / RUN).mkdir(parents=True)
    (reports / RUN / "answers.jsonl").write_text("".join(json.dumps(row(q.id)) + "\n" for q in GOLDEN))
    payload = {"run_id": RUN, "stage": "agent", "split": "tuning", "errors": {"count": 0, "ids": []}}
    (results / f"{RUN}.json").write_text(json.dumps(payload))
    state = SimpleNamespace(results=results, reports=reports, owner=Owner(), monkeypatch=monkeypatch,
                            calibration=tmp_path / "reports" / "calibration")
    for module, name, value in (
        (agent_grade, "RESULTS_DIR", results), (agent_grade, "load_golden", lambda final=False: GOLDEN),
        (agent_grade, "_git", lambda *a: "commit7"),
        (agent_grade, "show", lambda q, answer, header: state.owner.show(q, answer, header)),
        (calibrate, "REPORTS_DIR", reports), (calibrate, "load_golden", lambda final=False: GOLDEN),
        (calibrate, "CALIBRATION_DIR", state.calibration), (owner_grade, "REPORTS_DIR", reports),
    ):
        monkeypatch.setattr(module, name, value)
    monkeypatch.setattr("builtins.input", lambda prompt="": state.owner.input(prompt))
    return state


def labels(state) -> list[dict]:
    path = state.calibration / RUN / "owner_labels.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()]


def manifest(state) -> dict:
    return json.loads((state.calibration / RUN / "manifest.json").read_text())


# --- the rule comes from decision 26's text ---------------------------------------------------

def test_seed_target_and_subclaim_ids_are_parsed_from_decision_26():
    rule = agent_grade.load_sample_rule()
    assert (rule["seed"], rule["target"], rule["subclaim_ids"]) == (2026, 15, SUBCLAIMS)


def test_refuses_if_decision_26_owner_check_text_changed(grading, tmp_path):
    edited = tmp_path / "decisions.md"
    text = agent_grade.DECISIONS_PATH.read_text(encoding="utf-8")
    edited.write_text(text.replace("until 15 are labelled", "until 12 are labelled"), encoding="utf-8")
    grading.monkeypatch.setattr(agent_grade, "DECISIONS_PATH", edited)
    with pytest.raises(SystemExit, match="owner-check text has changed"):
        agent_grade.run_agent_grade(RUN)


# --- sample and additions ---------------------------------------------------------------------

def test_samples_validated_answers_in_seed_order_then_adds_unlabelled_subclaim_ids(grading):
    agent_grade.run_agent_grade(RUN)
    order = sample_order(ELIGIBLE, seed=2026)
    random_part = order[:15]
    # Q015 abstained and Q033 halted: never eligible, never added.
    expected_additions = [i for i in ("Q009", "Q021", "Q034") if i not in random_part]
    assert [qid for qid, _ in grading.owner.shown] == random_part + expected_additions
    m = manifest(grading)
    assert m["order"] == order and m["eligible_subclaim_ids"] == ["Q009", "Q021", "Q034"]
    assert m["complete"] and m["random_sample_ids"] == sorted(random_part)
    assert m["subclaim_addition_ids"] == sorted(expected_additions)
    assert {r["part"] for r in labels(grading) if r["id"] in expected_additions} == {"subclaim"}


def test_a_skip_in_the_random_sample_shows_the_next_answer(grading):
    order = sample_order(ELIGIBLE, seed=2026)
    grading.owner.key_for = lambda qid, header, attempt: "s" if qid == order[0] else "c"
    agent_grade.run_agent_grade(RUN)
    rows = labels(grading)
    assert rows[0] == {"id": order[0], "owner_label": "skipped", "part": "random"}
    assert manifest(grading)["random_sample_ids"] == sorted(order[1:16])


def test_a_subclaim_id_skipped_in_the_random_sample_is_graded_as_an_addition(grading):
    order = sample_order(ELIGIBLE, seed=2026)
    target = next(i for i in order if i in ("Q009", "Q021", "Q034"))
    grading.owner.key_for = lambda qid, header, attempt: "s" if qid == target and "sub-claim" not in header else "p"
    agent_grade.run_agent_grade(RUN)
    assert target in manifest(grading)["subclaim_addition_ids"]
    assert calibrate.read_labels(grading.calibration / RUN / "owner_labels.jsonl")[target] == "partial"


def test_no_skip_is_accepted_for_a_subclaim_addition(grading):
    order = sample_order(ELIGIBLE, seed=2026)
    additions = [i for i in ("Q009", "Q021", "Q034") if i not in order[:15]]
    assert additions, "fixture must leave at least one sub-claim ID outside the random sample"
    grading.owner.key_for = lambda qid, header, attempt: "s" if "sub-claim" in header and attempt == 1 else "i"
    agent_grade.run_agent_grade(RUN)
    assert grading.owner.prompts == 15 + 2 * len(additions)
    assert all(r["owner_label"] == "incorrect" for r in labels(grading) if r["part"] == "subclaim")


def test_an_interrupted_session_resumes_and_never_shows_a_labelled_answer_again(grading):
    grading.owner.key_for = lambda qid, header, attempt: "q" if len(grading.owner.shown) == 4 else "c"
    agent_grade.run_agent_grade(RUN)
    first = [qid for qid, _ in grading.owner.shown[:3]]
    assert [r["id"] for r in labels(grading)] == first and not manifest(grading).get("complete")
    grading.owner = Owner()
    agent_grade.run_agent_grade(RUN)
    shown_again = [qid for qid, _ in grading.owner.shown]
    assert not set(first) & set(shown_again)
    assert manifest(grading)["complete"] and manifest(grading)["git_commit"] == "commit7"


# --- refusals ---------------------------------------------------------------------------------

def refuses(state, match):
    with pytest.raises(SystemExit, match=match):
        agent_grade.run_agent_grade(RUN)
    assert state.owner.shown == []


def edit_results(state, **change):
    path = state.results / f"{RUN}.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), **change}))


def test_refuses_once_a_judge_run_exists(grading):
    (grading.reports / "j").mkdir()
    (grading.reports / "j" / "judge_meta.json").write_text(json.dumps({"source_run_id": RUN}))
    refuses(grading, "a judge run on")


def test_refuses_to_regrade_once_complete(grading):
    agent_grade.run_agent_grade(RUN)
    grading.owner = Owner()
    refuses(grading, "complete .*regrading is not allowed")


@pytest.mark.parametrize("change", [{"split": "held_out"}, {"stage": "run"}])
def test_refuses_anything_but_an_agent_tuning_run(grading, change):
    edit_results(grading, **change)
    refuses(grading, "not an agent tuning run")


def test_refuses_while_api_errors_remain(grading):
    edit_results(grading, errors={"count": 1, "ids": ["Q004"]})
    refuses(grading, "api_error questions")


def test_refuses_if_the_manifest_does_not_match(grading):
    grading.owner.key_for = lambda qid, header, attempt: "q"
    agent_grade.run_agent_grade(RUN)
    path = grading.calibration / RUN / "manifest.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "seed": 1}))
    grading.owner = Owner()
    refuses(grading, "does not match")


# --- calibrate score reads these labels unchanged ---------------------------------------------

def test_calibrate_score_reads_the_labels(grading):
    agent_grade.run_agent_grade(RUN)
    owner = calibrate.read_labels(grading.calibration / RUN / "owner_labels.jsonl")
    judge = {"run_id": "judge-1", "source_run_id": RUN, "config": {"judge": {"model": "m"}},
             "ids_by_outcome": {"correct": sorted(owner), "partial": [], "incorrect": []}}
    (grading.results / "judge-1.json").write_text(json.dumps(judge))
    written = {}
    for name, value in {"RESULTS_DIR": grading.results, "require_clean_tree": lambda: "c",
                        "run_config": lambda **kw: kw, "new_run_id": lambda stage: "cal-1",
                        "write_results": lambda run_id, p: written.setdefault("p", p) and run_id}.items():
        grading.monkeypatch.setattr(calibrate, name, value)
    calibrate.run_score("judge-1")
    assert written["p"]["agreement"]["n"] == len(owner) and written["p"]["agreement"]["count"] == len(owner)


def test_cli_dispatches_agent_grade(monkeypatch):
    seen = []
    monkeypatch.setattr(agent_grade, "run_agent_grade", seen.append)
    monkeypatch.setattr(sys, "argv", ["cite-and-seek", "eval", "agent-grade", "--run", RUN])
    cli.main()
    assert seen == [RUN]
