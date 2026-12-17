"""Decision 24 error remedies: regenerate errored IDs alone; re-judge judge_error on resume. Synthetic only."""

import json
import sys
from types import SimpleNamespace

import pytest
from test_eval_judge_cost import USAGE, judgments, stage  # noqa: F401  (stage is a fixture)

from cite_and_seek import cli
from cite_and_seek.eval import judge_stage, owner_grade, run_stage
from cite_and_seek.eval.decision24 import DECISIONS_PATH, load_rule
from cite_and_seek.eval.golden import GoldenQuestion
from cite_and_seek.eval.judge import JUDGE_PRICES, JudgeError, judge_cost_usd
from cite_and_seek.generation import PRICE_PER_MTOK, Answer, GenerationError

PRICE = PRICE_PER_MTOK["openai"]
RUN = "20261220T000000Z-relaxed-abc1234"
HIT = SimpleNamespace(chunk=SimpleNamespace(source_path="a.py", start_line=1, end_line=2))


def question(qid, answerable=True):
    return GoldenQuestion(id=qid, question=qid, category="c", difficulty="d", answerable=answerable,
                          expected_sources=(), source_type="code", expected_facts=("f",),
                          ground_truth_answer="r")


GOLDEN = [question("Q1"), question("Q2"), question("Q3", answerable=False), question("Q4")]


def ok_row(qid, answerable=True, abstained=False):
    text = "ABSTAIN: missing." if abstained else f"old answer {qid} [a.py:1-2]"
    return {"id": qid, "answerable": answerable, "retrieved": [["a.py", 1, 2]], "latency_s": 1.0,
            "error": None, "text": text, "abstained": abstained, "model": "gpt-5.4-mini-2026-03-17",
            "input_tokens": 100, "output_tokens": 10, "cached_input_tokens": 0, "reasoning_tokens": 0,
            "cost_usd": 0.0001, "request_id": "old"}


def error_row(qid):
    return {"id": qid, "answerable": True, "retrieved": [["a.py", 1, 2]], "latency_s": 1.0,
            "error": "status=incomplete reason=max_output_tokens"}


def fake_config(generation, **extra):
    return {"git_commit": "now", "split": {"seed": 2026}, "embedding_model": "minilm", "chunk_tokens": 200,
            "pipeline_k": 5, "generation": generation, "machine": {"chip": "now"},
            "versions": {"openai": "3.60.0"}, **extra}


class FakeGenerator:
    def __init__(self, fail=()):
        self.fail, self.calls = set(fail), []

    def prompt(self, question, hits):
        return "system", question

    def preflight(self, prompts):
        return [100] * len(prompts)

    def generate(self, question, hits):
        self.calls.append(question)
        if question in self.fail:
            raise GenerationError("status=incomplete reason=max_output_tokens")
        return Answer(text=f"new answer {question} [a.py:1-2]", abstained=False,
                      model="gpt-5.4-mini-2026-03-17", stop_reason="completed", input_tokens=120,
                      output_tokens=12, request_id="new")


@pytest.fixture
def regen(tmp_path, monkeypatch):
    results, reports = tmp_path / "results", tmp_path / "reports" / "runs"
    results.mkdir()
    (reports / RUN).mkdir(parents=True)
    rows = [ok_row("Q1"), error_row("Q2"), ok_row("Q3", answerable=False, abstained=True), error_row("Q4")]
    lines = [json.dumps(r, indent=None, separators=(", ", ": ")) for r in rows]
    (reports / RUN / "answers.jsonl").write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    generation = run_stage.generation_config("openai", "v03-relaxed")
    recorded = fake_config({**generation, "preflight": {"max_prompt_tokens": 1}, "response_models": ["m"]},
                           price_per_mtok_usd=PRICE, closed_book=False, k=5)
    payload = {"run_id": RUN, "stage": "relaxed", "split": "tuning", "config": recorded,
               **run_stage.summarize(rows, PRICE)}
    (results / f"{RUN}.json").write_text(json.dumps(payload), encoding="utf-8")
    generator = FakeGenerator()
    state = SimpleNamespace(results=results, reports=reports, lines=lines, generator=generator,
                            monkeypatch=monkeypatch)
    for name, value in {
        "RESULTS_DIR": results, "REPORTS_DIR": reports, "require_clean_tree": lambda: "commit7",
        "require_env_key": lambda name: None, "run_config": fake_config,
        "make_generator": lambda *args: state.generator, "load_golden": lambda final=False: GOLDEN,
        "build_retriever": lambda: SimpleNamespace(search=lambda q, k: [HIT]),
        "write_results": lambda run_id, p: (results / f"{run_id}.json").write_text(json.dumps(p)) and run_id,
    }.items():
        monkeypatch.setattr(run_stage, name, value)
    monkeypatch.setattr(owner_grade, "REPORTS_DIR", reports)
    return state


def results_of(state) -> dict:
    return json.loads((state.results / f"{RUN}.json").read_text(encoding="utf-8"))


def answer_lines(state) -> list[str]:
    return (state.reports / RUN / "answers.jsonl").read_text(encoding="utf-8").splitlines()


# --- regeneration ----------------------------------------------------------------------------

def test_regenerates_only_errored_ids_and_records_it(regen):
    run_stage.regenerate_errors(RUN)
    assert regen.generator.calls == ["Q2", "Q4"]
    lines = answer_lines(regen)
    assert lines[0] == regen.lines[0] and lines[2] == regen.lines[2]  # untouched rows: same bytes
    assert json.loads(lines[1])["text"] == "new answer Q2 [a.py:1-2]"
    side = (regen.reports / RUN / "regenerated_from_1.jsonl").read_text(encoding="utf-8").splitlines()
    assert side == [regen.lines[1], regen.lines[3]]
    payload = results_of(regen)
    assert payload["errors"] == {"count": 0, "ids": []}
    assert payload["run_id"] == RUN and payload["stage"] == "relaxed"
    assert payload["config"]["generation"]["response_models"] == ["gpt-5.4-mini-2026-03-17"]
    entry = payload["regenerations"][0]
    assert (entry["ids"], entry["still_errored"], entry["git_commit"]) == (["Q2", "Q4"], [], "commit7")
    assert entry["original_rows"] == "regenerated_from_1.jsonl"


def test_an_id_that_errors_again_stays_errored_and_can_be_retried(regen):
    regen.generator = FakeGenerator(fail={"Q4"})
    run_stage.regenerate_errors(RUN)
    assert results_of(regen)["errors"] == {"count": 1, "ids": ["Q4"]}
    regen.generator = FakeGenerator()
    run_stage.regenerate_errors(RUN)
    assert regen.generator.calls == ["Q4"]
    payload = results_of(regen)
    assert payload["errors"]["count"] == 0
    assert [e["ids"] for e in payload["regenerations"]] == [["Q2", "Q4"], ["Q4"]]
    assert (regen.reports / RUN / "regenerated_from_2.jsonl").is_file()


def test_refuses_when_the_run_has_no_errors(regen):
    run_stage.regenerate_errors(RUN)
    with pytest.raises(SystemExit, match="has no generation errors"):
        run_stage.regenerate_errors(RUN)


@pytest.mark.parametrize("filename", ["manifest.json", "owner_labels.partial.jsonl"])
def test_refuses_once_owner_grading_has_started(regen, filename):
    grades = regen.reports.parent / "owner_grades" / RUN
    grades.mkdir(parents=True)
    (grades / filename).write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit, match="owner grading has started"):
        run_stage.regenerate_errors(RUN)
    assert regen.generator.calls == []


def test_refuses_once_a_judge_run_exists(regen):
    (regen.reports / "judge-x").mkdir()
    (regen.reports / "judge-x" / "judge_meta.json").write_text(json.dumps({"source_run_id": RUN}),
                                                               encoding="utf-8")
    with pytest.raises(SystemExit, match="judge run on .* already exists"):
        run_stage.regenerate_errors(RUN)


def edit_recorded(state, change):
    payload = results_of(state)
    change(payload["config"])
    (state.results / f"{RUN}.json").write_text(json.dumps(payload), encoding="utf-8")


def test_refuses_a_non_openai_run(regen):
    edit_recorded(regen, lambda c: c["generation"].update(generator="ollama"))
    with pytest.raises(SystemExit, match="only openai runs"):
        run_stage.regenerate_errors(RUN)


@pytest.mark.parametrize("change", [
    lambda c: c["generation"].update(temperature=0.5),
    lambda c: c["generation"].update(system_prompt_sha256="other"),
    lambda c: c["versions"].update(openai="3.59.0"),
    lambda c: c.update(chunk_tokens=128),
])
def test_refuses_when_configuration_differs(regen, change):
    edit_recorded(regen, change)
    with pytest.raises(SystemExit, match="configuration differs"):
        run_stage.regenerate_errors(RUN)
    assert regen.generator.calls == []


def test_refuses_when_retrieval_differs(regen):
    other = SimpleNamespace(chunk=SimpleNamespace(source_path="b.py", start_line=1, end_line=2))
    regen.monkeypatch.setattr(run_stage, "build_retriever", lambda: SimpleNamespace(search=lambda q, k: [other]))
    with pytest.raises(SystemExit, match="retrieval for Q2 differs"):
        run_stage.regenerate_errors(RUN)
    assert regen.generator.calls == []


@pytest.mark.parametrize("extra", [["--prompt", "v03-relaxed"], ["--noise-control"], ["--closed-book"],
                                   ["--final"], ["--generator", "ollama"]])
def test_cli_refuses_other_flags_with_regenerate(monkeypatch, extra):
    monkeypatch.setattr(run_stage, "regenerate_errors", lambda run_id: pytest.fail("must refuse"))
    monkeypatch.setattr(sys, "argv", ["cite-and-seek", "eval", "run", "--regenerate-errors", RUN, *extra])
    with pytest.raises(SystemExit, match="takes its configuration from the run"):
        cli.main()


def test_cli_passes_the_run_id(monkeypatch):
    seen = []
    monkeypatch.setattr(run_stage, "regenerate_errors", seen.append)
    monkeypatch.setattr(sys, "argv", ["cite-and-seek", "eval", "run", "--regenerate-errors", RUN])
    cli.main()
    assert seen == [RUN]


# --- judge resume re-judges judge_error ------------------------------------------------------

def start_judge_run(stage, rows):
    run_dir = stage.reports / "judge-run"
    run_dir.mkdir()
    (run_dir / "judge_meta.json").write_text(json.dumps(judge_stage.judge_identity("src-run")), encoding="utf-8")
    (run_dir / "judgments.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


FAILED_CALL = {"usage": {"prompt_tokens": 300, "cached_tokens": 0, "output_tokens": 5, "thoughts_tokens": 0},
               "price_id": "through-2026-12-31", "cost_usd": 0.001}
LABELED_CALL = {**FAILED_CALL, "cost_usd": 0.002}


def test_resume_rejudges_only_judge_error_rows_and_keeps_their_cost(stage):  # noqa: F811
    start_judge_run(stage, [
        {"id": "Q1", "outcome": "partial", "reason": "kept", "call": LABELED_CALL},
        {"id": "Q5", "outcome": "judge_error", "reason": "not JSON", "call": FAILED_CALL},
    ])
    judge_stage.run_judge(None, closed_book=False, final=False, resume="judge-run")
    assert stage.judge.graded == ["answer five"]  # Q5 re-judged; Q1 left as judged
    payload = stage.written["payload"]
    assert payload["ids_by_outcome"]["partial"] == ["Q1"] and payload["ids_by_outcome"]["correct"] == ["Q5"]
    assert payload["ids_by_outcome"]["judge_error"] == []
    cost = payload["cost"]
    assert (cost["requests"], cost["superseded_judge_error_requests"], cost["cost_complete"]) == (3, 1, True)
    assert cost["usd"] == pytest.approx(0.002 + 0.001 + judge_cost_usd(USAGE, JUDGE_PRICES[0]), abs=1e-6)
    assert cost["prompt_tokens"] == 300 + 300 + USAGE.prompt_tokens


def test_second_resume_still_counts_the_superseded_attempt(stage):  # noqa: F811
    new_call = {**LABELED_CALL, "cost_usd": 0.004}
    start_judge_run(stage, [
        {"id": "Q1", "outcome": "partial", "reason": "kept", "call": LABELED_CALL},
        {"id": "Q5", "outcome": "judge_error", "reason": "not JSON", "call": FAILED_CALL},
        {"id": "Q5", "outcome": "correct", "reason": "re-judged", "call": new_call},
    ])
    judge_stage.run_judge(None, closed_book=False, final=False, resume="judge-run")
    assert stage.judge.graded == []  # nothing left to do
    cost = stage.written["payload"]["cost"]
    assert (cost["requests"], cost["superseded_judge_error_requests"]) == (3, 1)
    assert cost["usd"] == pytest.approx(0.002 + 0.001 + 0.004)


def test_a_judge_error_again_on_resume_stays_judge_error(stage):  # noqa: F811
    def fail(*args):
        error = JudgeError("judge response is not JSON")
        error.usage = USAGE
        raise error

    stage.judge.grade = fail
    start_judge_run(stage, [{"id": "Q1", "outcome": "judge_error", "reason": "x", "call": FAILED_CALL}])
    judge_stage.run_judge(None, closed_book=False, final=False, resume="judge-run")
    payload = stage.written["payload"]
    assert payload["ids_by_outcome"]["judge_error"] == ["Q1", "Q5"]
    assert payload["cost"]["superseded_judge_error_requests"] == 1


# --- decision 24 amendment -------------------------------------------------------------------

def test_amendment_recorded_and_pinned_text_unchanged():
    text = DECISIONS_PATH.read_text(encoding="utf-8")
    section = text[text.index("## 24. v0.3 preregistration"):]
    section = section[:section.index("\n## ", 5)]
    assert "**Amended (2026-12-16), error remedies:**" in section
    assert "`eval run --regenerate-errors <run_id>`" in section and "never a full rerun" in section
    assert "`eval judge --resume <judge_run_id>`" in section
    load_rule()  # the pinned lines and keep rule still hash to the preregistered text
