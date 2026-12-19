"""The agent api_error remedy (decision 26; decision 24's amendment): regenerate api_error questions alone,
with identical configuration. Synthetic questions, fixture corpus, scripted model only."""

import json

import pytest
from test_eval_agent_run import GOOD, READ, RUN, agent, rows  # noqa: F401  (agent is a fixture)

from cite_and_seek.agent.loop import ModelAPIError
from cite_and_seek.eval import agent_run, calibrate, owner_grade, run_stage
from cite_and_seek.eval.runinfo import DirtyTreeError


@pytest.fixture
def remedy(agent, tmp_path, monkeypatch):  # noqa: F811
    results = tmp_path / "results"
    results.mkdir()

    def write(run_id, payload):
        (results / f"{run_id}.json").write_text(json.dumps(payload), encoding="utf-8")
        return run_id

    for module in (agent_run, run_stage):
        monkeypatch.setattr(module, "RESULTS_DIR", results)
    monkeypatch.setattr(agent_run, "write_results", write)
    monkeypatch.setattr(owner_grade, "REPORTS_DIR", agent.reports)
    monkeypatch.setattr(calibrate, "CALIBRATION_DIR", tmp_path / "reports" / "calibration")
    monkeypatch.setattr(run_stage, "require_clean_tree", lambda: "abc")
    agent_run.run_agent(final=False)  # Q5 halts with api_error; Q4 and Q6 with validation_failed_twice
    agent.results = results
    agent.lines_before = (agent.reports / RUN / "answers.jsonl").read_text(encoding="utf-8").splitlines()
    agent.model.questions_started.clear()
    return agent


def results_of(state) -> dict:
    return json.loads((state.results / f"{RUN}.json").read_text(encoding="utf-8"))


def test_regenerates_only_the_api_error_question_and_records_it(remedy):
    remedy.model.by_question["question Q5"] = [READ(), GOOD()]
    agent_run.regenerate_api_errors(RUN)
    # Only Q5 ran again: the budget-type halts on Q4 and Q6 are agent outcomes and are never regenerated.
    assert remedy.model.questions_started == ["question Q5"]
    after = (remedy.reports / RUN / "answers.jsonl").read_text(encoding="utf-8").splitlines()
    assert [a == b for a, b in zip(after, remedy.lines_before)] == [True, True, True, True, False, True]
    assert rows(remedy)["Q5"]["state"] == "answered"
    side = (remedy.reports / RUN / "regenerated_from_1.jsonl").read_text(encoding="utf-8").splitlines()
    assert side == [remedy.lines_before[4]]
    payload = results_of(remedy)
    assert payload["errors"] == {"count": 0, "ids": []}
    assert payload["ids"]["answered"] == ["Q1", "Q5"]
    record = payload["regenerations"][0]
    assert (record["ids"], record["still_errored"], record["git_commit"]) == (["Q5"], [], "abc")
    assert record["original_rows"] == "regenerated_from_1.jsonl"
    assert record["preflight"]["estimated_cost_usd_upper_bound"] == 0.5


def test_the_original_trace_is_kept_beside_the_new_one(remedy):
    remedy.model.by_question["question Q5"] = [READ(), GOOD()]
    agent_run.regenerate_api_errors(RUN)
    traces = remedy.reports / RUN / "traces" / "Q5"
    assert (traces / "trace.jsonl").is_file() and (traces / "regen-1" / "trace.jsonl").is_file()
    assert rows(remedy)["Q5"]["trace"] == "traces/Q5/regen-1/trace.jsonl"


def test_an_api_error_again_stays_errored_and_can_be_retried(remedy):
    remedy.model.by_question["question Q5"] = [ModelAPIError("bad request", status=400)]
    agent_run.regenerate_api_errors(RUN)
    assert results_of(remedy)["errors"]["ids"] == ["Q5"]
    remedy.model.by_question["question Q5"] = [READ(), GOOD()]
    agent_run.regenerate_api_errors(RUN)
    payload = results_of(remedy)
    assert [r["still_errored"] for r in payload["regenerations"]] == [["Q5"], []]
    assert (remedy.reports / RUN / "regenerated_from_2.jsonl").is_file()
    assert (remedy.reports / RUN / "traces" / "Q5" / "regen-2" / "trace.jsonl").is_file()


def test_run_stage_hands_agent_runs_to_the_agent_remedy(remedy):
    remedy.model.by_question["question Q5"] = [READ(), GOOD()]
    run_stage.regenerate_errors(RUN)
    assert results_of(remedy)["regenerations"][0]["ids"] == ["Q5"]


def refuses(remedy, match):
    with pytest.raises(SystemExit, match=match):
        agent_run.regenerate_api_errors(RUN)
    assert remedy.model.questions_started == []


def test_refuses_when_the_run_has_no_api_errors(remedy):
    remedy.model.by_question["question Q5"] = [READ(), GOOD()]
    agent_run.regenerate_api_errors(RUN)
    remedy.model.questions_started.clear()
    refuses(remedy, "no api_error questions")


@pytest.mark.parametrize("where", ["calibration", "owner_grades"])
def test_refuses_once_owner_grading_has_started(remedy, where):
    path = remedy.reports.parent / where / RUN
    path.mkdir(parents=True)
    if where == "calibration":
        (path / "owner_labels.jsonl").write_text("", encoding="utf-8")
    refuses(remedy, "owner grading has started")


def test_refuses_once_a_judge_run_exists(remedy):
    (remedy.reports / "some-judge").mkdir()
    (remedy.reports / "some-judge" / "judge_meta.json").write_text(json.dumps({"source_run_id": RUN}))
    refuses(remedy, "a judge run on")


def test_refuses_when_the_agent_instructions_changed(remedy, monkeypatch):
    monkeypatch.setattr(agent_run, "AGENT_INSTRUCTIONS_SHA256", "0" * 64)
    refuses(remedy, r"configuration differs .*generation.agent_instructions_sha256")


def test_refuses_when_the_corpus_changed(remedy):
    (remedy.corpus / "code" / "payments.py").write_text("changed\n", encoding="utf-8")
    refuses(remedy, r"configuration differs .*corpus_manifest_sha256")


def test_refuses_a_non_agent_run(remedy):
    payload = results_of(remedy)
    payload["stage"] = "run"
    (remedy.results / f"{RUN}.json").write_text(json.dumps(payload), encoding="utf-8")
    refuses(remedy, "not an agent run")


def test_refuses_on_a_dirty_tree(remedy, monkeypatch):
    def dirty():
        raise DirtyTreeError("refusing to run: 1 uncommitted path(s)")

    monkeypatch.setattr(agent_run, "require_clean_tree", dirty)
    with pytest.raises(DirtyTreeError):
        agent_run.regenerate_api_errors(RUN)
    assert remedy.model.questions_started == []
