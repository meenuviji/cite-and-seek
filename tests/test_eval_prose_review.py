"""Prose-refusal review (`eval prose-review`, decision 26, contract section 9): both arms shuffled, arm
hidden, key map apart, blind to the agent's judge. Synthetic only."""

import json
import random
import sys
from types import SimpleNamespace

import pytest
from test_eval_agent_remedy import remedy  # noqa: F401  (fixture)
from test_eval_agent_run import RUN as AGENT_TUNING_RUN
from test_eval_agent_run import agent  # noqa: F401  (fixture)

from cite_and_seek import cli
from cite_and_seek.eval import agent_run, owner_grade, prose_review
from cite_and_seek.eval.golden import GoldenQuestion

RAG = "20261218T170543Z-run-b3194e0"
AGENT = "20261230T000000Z-agent-abc1234"


def question(qid, answerable=True):
    return GoldenQuestion(id=qid, question=f"question text {qid}", category="c", difficulty="d",
                          answerable=answerable, expected_sources=(), source_type="code",
                          expected_facts=("secret fact",), ground_truth_answer="secret reference")


GOLDEN = [question("Q1"), question("Q2"), question("Q3"), question("Q4", answerable=False)]


def rag_row(qid, abstained=False):
    return {"id": qid, "error": None, "abstained": abstained,
            "text": "ABSTAIN: missing." if abstained else f"rag says {qid} [app/a.py:1-2]"}


def agent_row(qid, state="answered"):
    if state == "halted":
        return {"id": qid, "error": "halted: budget", "abstained": False, "text": None, "state": state}
    if state == "abstained":
        return {"id": qid, "error": None, "abstained": True, "text": None, "state": state}
    return {"id": qid, "error": None, "abstained": False, "text": f"agent says {qid} [app/a.py:1-2]",
            "state": state}


RAG_ROWS = [rag_row("Q1"), rag_row("Q2"), rag_row("Q3", abstained=True), rag_row("Q4")]
AGENT_ROWS = [agent_row("Q1"), agent_row("Q2", "halted"), agent_row("Q3"), agent_row("Q4", "abstained")]
# Answered: RAG Q1, Q2, Q4; agent Q1, Q3.
ITEMS = sorted([("agent", AGENT, "Q1"), ("agent", AGENT, "Q3"),
                ("rag", RAG, "Q1"), ("rag", RAG, "Q2"), ("rag", RAG, "Q4")])


@pytest.fixture
def review(tmp_path, monkeypatch):
    results, reports = tmp_path / "results", tmp_path / "reports" / "runs"
    results.mkdir()
    for run, stage, rows in ((RAG, "run", RAG_ROWS), (AGENT, "agent", AGENT_ROWS)):
        (reports / run).mkdir(parents=True)
        (reports / run / "answers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        (results / f"{run}.json").write_text(json.dumps(
            {"run_id": run, "stage": stage, "split": "held_out", "errors": {"count": 0, "ids": []}}))
    state = SimpleNamespace(results=results, reports=reports, answers=[], monkeypatch=monkeypatch,
                            out=tmp_path / "reports" / "prose_review" / AGENT)
    for module, name, value in (
        (prose_review, "RESULTS_DIR", results), (prose_review, "REPORTS_DIR", reports),
        (prose_review, "load_golden", lambda final=False: GOLDEN if final else pytest.fail("held-out only")),
        (prose_review, "_git", lambda *a: "commit7"), (owner_grade, "REPORTS_DIR", reports),
    ):
        monkeypatch.setattr(module, name, value)
    monkeypatch.setattr("builtins.input", lambda prompt="": state.answers.pop(0))
    return state


def labels(state) -> list[dict]:
    return [json.loads(line) for line in (state.out / "labels.jsonl").read_text().splitlines()]


def test_items_are_both_arms_answered_rows_shuffled_with_the_seed(review):
    review.answers = ["n"] * 5
    prose_review.run_prose_review(RAG, AGENT)
    expected = list(ITEMS)
    random.Random(2026).shuffle(expected)
    key_map = json.loads((review.out / "key_map.json").read_text())
    assert [(v["arm"], v["run_id"], v["id"]) for v in key_map.values()] == expected
    assert list(key_map) == ["P01", "P02", "P03", "P04", "P05"]
    assert json.loads((review.out / "manifest.json").read_text())["keys"] == list(key_map)


def test_the_display_hides_arm_runs_reference_and_facts(review, capsys):
    review.answers = ["n"] * 5
    prose_review.run_prose_review(RAG, AGENT)
    # Every item display (the completion line after the last label names the labels path).
    shown = capsys.readouterr().out.split("all 5 labelled")[0]
    assert "rag says Q1" in shown and "agent says Q3" in shown and "question text Q1" in shown
    for hidden in (RAG, AGENT, "secret reference", "secret fact", '"arm"', "rag]", "agent]"):
        assert hidden not in shown


def test_labels_hold_only_key_and_yes_no_and_become_final(review):
    review.answers = ["y", "n", "n", "n", "y"]
    prose_review.run_prose_review(RAG, AGENT)
    rows = labels(review)
    assert [r["prose_refusal"] for r in rows] == [True, False, False, False, True]
    assert all(set(r) == {"key", "prose_refusal"} for r in rows)
    assert not (review.out / "labels.partial.jsonl").exists()


def test_an_interrupted_review_resumes_and_a_final_one_is_closed(review, capsys):
    review.answers = ["y", "n", "q"]
    prose_review.run_prose_review(RAG, AGENT)
    assert not (review.out / "labels.jsonl").exists()
    capsys.readouterr()
    review.answers = ["n", "n", "n"]
    prose_review.run_prose_review(RAG, AGENT)
    shown = capsys.readouterr().out
    assert "P01 =====" not in shown and "P02 =====" not in shown and "P03 =====" in shown
    assert [r["key"] for r in labels(review)] == ["P01", "P02", "P03", "P04", "P05"]
    with pytest.raises(SystemExit, match="final"):
        prose_review.run_prose_review(RAG, AGENT)


def test_no_skip_is_accepted(review):
    review.answers = ["s", "", "n", "n", "n", "n", "n"]
    prose_review.run_prose_review(RAG, AGENT)
    assert len(labels(review)) == 5 and review.answers == []


def refuses(review, match):
    with pytest.raises(SystemExit, match=match):
        prose_review.run_prose_review(RAG, AGENT)
    assert not review.out.exists()


def edit(review, run, **change):
    path = review.results / f"{run}.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), **change}))


def test_refuses_once_a_judge_run_on_the_agent_run_exists(review):
    (review.reports / "j").mkdir()
    (review.reports / "j" / "judge_meta.json").write_text(json.dumps({"source_run_id": AGENT}))
    refuses(review, "a judge run on")


@pytest.mark.parametrize("run", [RAG, AGENT])
def test_refuses_tuning_runs(review, run):
    edit(review, run, split="tuning")
    refuses(review, "held-out runs only")


def test_refuses_swapped_arms(review):
    with pytest.raises(SystemExit, match="must be a RAG run"):
        prose_review.run_prose_review(AGENT, RAG)


def test_refuses_while_errors_remain(review):
    edit(review, AGENT, errors={"count": 1, "ids": ["Q2"]})
    refuses(review, "remedy them first")


def test_refuses_runs_that_do_not_cover_the_held_out_split(review):
    path = review.reports / AGENT / "answers.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in AGENT_ROWS[:3]))
    refuses(review, "cover exactly the held-out split")


def test_refuses_if_the_manifest_does_not_match(review):
    review.answers = ["q"]
    prose_review.run_prose_review(RAG, AGENT)
    path = review.out / "manifest.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "seed": 1}))
    with pytest.raises(SystemExit, match="does not match"):
        prose_review.run_prose_review(RAG, AGENT)


def test_regeneration_refuses_once_a_prose_review_has_started(remedy, monkeypatch):  # noqa: F811
    monkeypatch.setattr(prose_review, "REPORTS_DIR", remedy.reports)
    prose_review.review_dir(AGENT_TUNING_RUN).mkdir(parents=True)
    with pytest.raises(SystemExit, match="owner grading has started"):
        agent_run.regenerate_api_errors(AGENT_TUNING_RUN)


def test_cli_dispatches_prose_review(monkeypatch):
    seen = []
    monkeypatch.setattr(prose_review, "run_prose_review", lambda rag, agent: seen.append((rag, agent)))
    monkeypatch.setattr(sys, "argv", ["cite-and-seek", "eval", "prose-review", "--rag", RAG, "--agent", AGENT])
    cli.main()
    assert seen == [(RAG, AGENT)]
