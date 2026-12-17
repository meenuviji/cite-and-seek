"""Blind owner grading (decision 24): synthetic runs and golden questions only."""

import builtins
import inspect
import json

import pytest

from cite_and_seek.eval import owner_grade
from cite_and_seek.eval.golden import GoldenQuestion

BASELINE, VARIANT = "base-run", "variant-run"


def question(qid: str, answerable: bool = True) -> GoldenQuestion:
    return GoldenQuestion(id=qid, question=f"synthetic question {qid}", category="c", difficulty="d",
                          answerable=answerable, expected_sources=(), source_type="code",
                          expected_facts=(f"fact {qid}",), ground_truth_answer=f"reference {qid}")


def row(qid: str, abstained: bool | None) -> dict:
    """abstained=None means a generation error (no answer fields, as run_stage writes it)."""
    if abstained is None:
        return {"id": qid, "error": "stop_reason=length"}
    text = "ABSTAIN: missing." if abstained else f"variant answer {qid}"
    return {"id": qid, "error": None, "abstained": abstained, "text": text}


# id: (answerable, baseline abstained, variant abstained); flips are Q1 and Q6.
CASES = {"Q1": (True, True, False), "Q2": (True, False, False), "Q3": (True, False, True),
         "Q4": (False, True, False), "Q5": (True, True, None), "Q6": (True, True, False)}


def write_run(reports, run_id: str, rows: list[dict]) -> None:
    (reports / run_id).mkdir(parents=True)
    (reports / run_id / "answers.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


@pytest.fixture
def env(tmp_path, monkeypatch):
    reports = tmp_path / "reports" / "runs"
    write_run(reports, BASELINE, [row(i, b) for i, (_, b, _) in CASES.items()])
    write_run(reports, VARIANT, [row(i, v) for i, (_, _, v) in CASES.items()])
    monkeypatch.setattr(owner_grade, "REPORTS_DIR", reports)
    monkeypatch.setattr(owner_grade, "load_golden",
                        lambda: [question(i, a) for i, (a, _, _) in CASES.items()])
    monkeypatch.setattr(owner_grade, "_git", lambda *args: "abc123")
    return reports


def feed(monkeypatch, keys: list[str]) -> list[str]:
    """Scripted input; returns the list so a test can check it was consumed."""
    pending = list(keys)
    monkeypatch.setattr(builtins, "input", lambda prompt="": pending.pop(0))
    return pending


def labels_dir(reports):
    return reports.parent / "owner_grades" / VARIANT


def read_jsonl(path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_flipped_ids_only_abstained_to_answered_on_answerable():
    baseline = {i: row(i, b) for i, (_, b, _) in CASES.items()}
    variant = {i: row(i, v) for i, (_, _, v) in CASES.items()}
    answerable = {i for i, (a, _, _) in CASES.items() if a}
    assert owner_grade.flipped_ids(baseline, variant, answerable) == ["Q1", "Q6"]


def test_error_in_baseline_is_not_a_flip():
    baseline, variant = {"Q1": row("Q1", None)}, {"Q1": row("Q1", False)}
    assert owner_grade.flipped_ids(baseline, variant, {"Q1"}) == []


def test_grades_every_flipped_id_and_finalizes(env, monkeypatch, capsys):
    pending = feed(monkeypatch, ["x", "s", "c", "p"])  # invalid keys and skip are re-asked
    owner_grade.run_owner_grade(VARIANT, BASELINE)
    assert pending == []
    out_dir = labels_dir(env)
    assert read_jsonl(out_dir / "owner_labels.jsonl") == [
        {"id": "Q1", "owner_label": "correct"}, {"id": "Q6", "owner_label": "partial"}]
    assert not (out_dir / "owner_labels.partial.jsonl").exists()
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["ids"] == ["Q1", "Q6"]
    assert (manifest["variant_run_id"], manifest["baseline_run_id"]) == (VARIANT, BASELINE)
    assert manifest["git_commit"] == "abc123"
    out = capsys.readouterr().out
    assert "variant answer Q1" in out and "reference Q6" in out
    assert "synthetic question Q2" not in out  # not a flip


def test_refuses_when_final_labels_exist_and_leaves_them_untouched(env, monkeypatch):
    out_dir = labels_dir(env)
    out_dir.mkdir(parents=True)
    final = out_dir / "owner_labels.jsonl"
    final.write_bytes(b'{"id": "Q1", "owner_label": "incorrect"}\n')
    feed(monkeypatch, [])
    with pytest.raises(SystemExit, match="regrading is not allowed"):
        owner_grade.run_owner_grade(VARIANT, BASELINE)
    assert final.read_bytes() == b'{"id": "Q1", "owner_label": "incorrect"}\n'


def test_refuses_when_a_judge_run_on_the_variant_exists(env, monkeypatch):
    (env / "judge-run").mkdir()
    (env / "judge-run" / "judge_meta.json").write_text(
        json.dumps({"source_run_id": VARIANT}), encoding="utf-8")
    feed(monkeypatch, [])
    with pytest.raises(SystemExit, match="owner grading must come first"):
        owner_grade.run_owner_grade(VARIANT, BASELINE)
    assert not labels_dir(env).exists()


def test_refuses_when_runs_do_not_cover_the_split(env, monkeypatch):
    rows = [row(i, v) for i, (_, _, v) in CASES.items() if i != "Q6"]
    (env / VARIANT / "answers.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    with pytest.raises(SystemExit, match="exactly the tuning split"):
        owner_grade.run_owner_grade(VARIANT, BASELINE)


def test_quit_then_resume_never_reshows_a_labeled_id(env, monkeypatch, capsys):
    feed(monkeypatch, ["i", "q"])
    owner_grade.run_owner_grade(VARIANT, BASELINE)
    out_dir = labels_dir(env)
    assert not (out_dir / "owner_labels.jsonl").exists()
    assert read_jsonl(out_dir / "owner_labels.partial.jsonl") == [{"id": "Q1", "owner_label": "incorrect"}]
    capsys.readouterr()

    feed(monkeypatch, ["c"])
    owner_grade.run_owner_grade(VARIANT, BASELINE)
    out = capsys.readouterr().out
    assert "variant answer Q1" not in out and "variant answer Q6" in out
    assert read_jsonl(out_dir / "owner_labels.jsonl") == [
        {"id": "Q1", "owner_label": "incorrect"}, {"id": "Q6", "owner_label": "correct"}]


def test_resume_refuses_a_manifest_for_other_runs(env, monkeypatch):
    out_dir = labels_dir(env)
    out_dir.mkdir(parents=True)
    (out_dir / "manifest.json").write_text(json.dumps(
        {"variant_run_id": VARIANT, "baseline_run_id": "other", "ids": ["Q1", "Q6"]}), encoding="utf-8")
    feed(monkeypatch, [])
    with pytest.raises(SystemExit, match="does not match"):
        owner_grade.run_owner_grade(VARIANT, BASELINE)


def test_no_flips_finalizes_an_empty_label_file(env, monkeypatch):
    rows = [row(i, b) for i, (_, b, _) in CASES.items()]  # variant identical to baseline
    (env / VARIANT / "answers.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    feed(monkeypatch, [])
    owner_grade.run_owner_grade(VARIANT, BASELINE)
    assert (labels_dir(env) / "owner_labels.jsonl").read_text(encoding="utf-8") == ""


def test_never_displays_judge_output(env, monkeypatch, capsys):
    # A judge run on another source, holding sentinel labels and reasons.
    (env / "judge-other").mkdir()
    (env / "judge-other" / "judge_meta.json").write_text(
        json.dumps({"source_run_id": BASELINE}), encoding="utf-8")
    (env / "judge-other" / "judgments.jsonl").write_text(
        json.dumps({"id": "Q1", "outcome": "SENTINEL_LABEL", "reason": "SENTINEL_REASON"}) + "\n",
        encoding="utf-8")
    feed(monkeypatch, ["c", "c"])
    owner_grade.run_owner_grade(VARIANT, BASELINE)
    assert "SENTINEL" not in capsys.readouterr().out


def test_module_never_references_judge_labels():
    source = inspect.getsource(owner_grade)
    for needle in ("judgments", "ids_by_outcome", "-judge-", "RESULTS_DIR"):
        assert needle not in source
