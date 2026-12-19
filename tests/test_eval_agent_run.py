"""`eval run --system agent` (decision 26, plan step 2): synthetic questions, fixture corpus, scripted
model. No network, no golden data."""

import json
import sys
from types import SimpleNamespace

import pytest
from test_eval_judge_cost import stage  # noqa: F401  (stage is a fixture)

from agent_fakes import FakeRetriever, build_project, call
from cite_and_seek import cli
from cite_and_seek.agent.loop import AGENT_INSTRUCTIONS_SHA256, ModelAPIError, ModelTurn
from cite_and_seek.eval import agent_run, calibrate, judge_stage
from cite_and_seek.eval.golden import GoldenQuestion
from cite_and_seek.eval.runinfo import DirtyTreeError
from cite_and_seek.generation import OPENAI_MODEL_ID

RUN = "run-agent"
READ = lambda: call("read_file", path="code/orders.py", start=1, end=10)  # noqa: E731
GOOD = lambda: call("propose_answer", answer="Orders over 50 items raise [code/orders.py:5-7].",  # noqa: E731
                    citations=["code/orders.py:5-7"])
UNREAD = lambda: call("propose_answer", answer="Cancel sets a flag [code/orders.py:11-13].",  # noqa: E731
                      citations=["code/orders.py:11-13"])
ABSTAIN = lambda: call("abstain", reason="no lines cover it")  # noqa: E731


def question(qid, answerable=True):
    return GoldenQuestion(id=qid, question=f"question {qid}", category="c", difficulty="d",
                          answerable=answerable, expected_sources=(), source_type="code",
                          expected_facts=("fact",), ground_truth_answer="reference")


GOLDEN = [question("Q1"), question("Q2"), question("Q3", answerable=False), question("Q4"), question("Q5"),
          question("Q6", answerable=False)]


def scripts() -> dict[str, list]:
    return {
        "question Q1": [READ(), GOOD()],  # validated answer
        "question Q2": [ABSTAIN()],  # false abstention
        "question Q3": [ABSTAIN()],  # correct abstention
        "question Q4": [READ(), UNREAD(), UNREAD()],  # halted: validation_failed_twice
        "question Q5": [READ(), ModelAPIError("bad request", status=400)],  # halted: api_error
        "question Q6": [READ(), UNREAD(), UNREAD()],  # unanswerable, halted: not a correct abstention
    }


class DispatchModel:
    """Scripted turns per question, read from the first input item. Unscripted questions abstain."""

    def __init__(self, by_question: dict[str, list]):
        self.by_question = by_question
        self.questions_started = []

    def _question(self, request) -> str:
        return request.input[0]["content"].split("\n")[1]

    def count_input_tokens(self, request, *, timeout_s):
        return 1000

    def respond(self, request, *, timeout_s):
        q = self._question(request)
        if len(request.input) == 1:
            self.questions_started.append(q)
        script = self.by_question.setdefault(q, [ABSTAIN()])
        item = script.pop(0)
        if isinstance(item, Exception):
            raise item
        return ModelTurn(tool_call=item, input_tokens=1000, output_tokens=50, model=OPENAI_MODEL_ID)


@pytest.fixture
def agent(tmp_path, monkeypatch):
    corpus = build_project(tmp_path)
    reports = tmp_path / "reports" / "runs"
    results = tmp_path / "agent_run_results"  # its own folder: other fixtures create tmp_path/results
    results.mkdir()
    state = SimpleNamespace(reports=reports, results=results, written={}, model=DispatchModel(scripts()),
                            golden=list(GOLDEN), calls=[], corpus=corpus, final_loaded=[])
    for name, value in {
        "CORPUS_ROOT": corpus, "REPORTS_DIR": reports, "RESULTS_DIR": results,
        "require_clean_tree": lambda: state.calls.append("clean") or "abc",
        "require_env_key": lambda name: state.calls.append(name),
        "load_golden": lambda final=False: state.final_loaded.append(final) or state.golden,
        "make_model": lambda: state.calls.append("model") or state.model,
        "make_retriever": lambda root: FakeRetriever(),
        "run_config": lambda generation=None, **extra: {"generation": generation, **extra},
        "new_run_id": lambda stage: f"run-{stage}",
        "write_results": lambda run_id, payload: state.written.setdefault("payload", payload) and run_id,
    }.items():
        monkeypatch.setattr(agent_run, name, value)
    return state


def rows(state) -> dict[str, dict]:
    path = state.reports / RUN / "answers.jsonl"
    return {r["id"]: r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())}


# --- rows in the shape the judge and calibration read ---------------------------------------

def test_terminal_states_map_onto_the_rag_row_fields(agent):
    agent_run.run_agent(final=False)
    r = rows(agent)
    assert (r["Q1"]["error"], r["Q1"]["abstained"], r["Q1"]["state"]) == (None, False, "answered")
    # The judge reads source_path citations, as for RAG (contract section 6); the agent's text is kept.
    assert r["Q1"]["text"] == "Orders over 50 items raise [app/orders.py:5-7]."
    assert r["Q1"]["answer_as_cited"] == "Orders over 50 items raise [code/orders.py:5-7]."
    assert r["Q1"]["source_citations"] == ["app/orders.py:5-7"]
    assert (r["Q2"]["error"], r["Q2"]["abstained"], r["Q2"]["text"]) == (None, True, None)
    assert r["Q2"]["abstain_reason"] == "no lines cover it"
    assert (r["Q4"]["error"], r["Q4"]["abstained"]) == ("halted: validation_failed_twice", False)
    assert r["Q5"]["error"] == "halted: api_error"


def test_each_row_records_the_reported_model_and_its_numbers(agent):
    agent_run.run_agent(final=False)
    q1 = rows(agent)["Q1"]
    assert (q1["model"], q1["response_models"]) == (OPENAI_MODEL_ID, [OPENAI_MODEL_ID])
    assert (q1["steps"], q1["tool_calls"], q1["refusals"]) == (2, {"read_file": 1, "propose_answer": 1}, 0)
    assert (q1["input_tokens"], q1["output_tokens"]) == (2000, 100)
    assert q1["cost_usd"] > 0 and q1["latency_s"] >= 0
    assert q1["files_read"] == ["code/orders.py"] and q1["files_search_hit"] == []
    assert agent.written["payload"]["config"]["generation"]["response_models"] == [OPENAI_MODEL_ID]


def test_each_question_has_its_own_trace_under_reports(agent):
    agent_run.run_agent(final=False)
    for qid in ("Q1", "Q2", "Q3", "Q4", "Q5", "Q6"):
        trace = agent.reports / RUN / "traces" / qid / "trace.jsonl"
        assert trace.is_file() and rows(agent)[qid]["trace"] == f"traces/{qid}/trace.jsonl"


def test_summary_counts_only_abstain_as_abstention_and_only_api_error_as_error(agent):
    agent_run.run_agent(final=False)
    p = agent.written["payload"]
    assert (p["stage"], p["split"], p["n_questions"]) == ("agent", "tuning", 6)
    assert p["errors"] == {"count": 1, "ids": ["Q5"]}
    assert p["halted"]["by_reason"] == {"api_error": ["Q5"], "validation_failed_twice": ["Q4", "Q6"]}
    m = p["metrics"]
    # Q5 (api_error) is left out of the rates; the Q6 halt stays in and is not a correct abstention.
    assert (m["correct_abstention"]["count"], m["correct_abstention"]["n"]) == (1, 2)
    assert (m["false_abstention"]["count"], m["false_abstention"]["n"]) == (1, 3)
    assert p["ids"] == {"false_abstention": ["Q2"], "missed_abstention": ["Q6"], "answered": ["Q1"]}
    assert [q["id"] for q in p["per_question"]] == ["Q1", "Q2", "Q3", "Q4", "Q5", "Q6"]
    assert p["tool_calls"]["read_file"] == 4
    # Verdict codes per failed attempt, codes only: Q4 and Q6 failed twice on not_read.
    codes = {q["id"]: q["validation_errors"] for q in p["per_question"]}
    assert codes["Q4"] == codes["Q6"] == [["not_read"], ["not_read"]] and codes["Q1"] == []
    assert p["validation_error_codes"] == {"not_read": 4}
    assert p["usage"]["cost_usd"] > 0


def test_results_hold_no_question_or_answer_text(agent):
    agent_run.run_agent(final=False)
    text = json.dumps(agent.written["payload"])
    assert "question Q1" not in text and "Orders over 50" not in text and "no lines cover it" not in text


def test_judged_text_maps_every_inline_citation_and_nothing_else():
    from cite_and_seek.agent.validator import Citation
    result = SimpleNamespace(
        answer="A [code/orders.py:5-7] and B [code/payments.py:1-3]; again [code/orders.py:5-7].",
        citations=(Citation("code/orders.py", 5, 7), Citation("code/payments.py", 1, 3)),
        source_citations=(Citation("app/orders.py", 5, 7), Citation("app/payments.py", 1, 3)))
    assert agent_run.judged_text(result) == \
        "A [app/orders.py:5-7] and B [app/payments.py:1-3]; again [app/orders.py:5-7]."
    assert agent_run.judged_text(SimpleNamespace(answer=None)) is None


# --- configuration ----------------------------------------------------------------------------

def test_generation_config_records_the_agent_not_the_rag_prompt():
    generation = agent_run.agent_generation_config()
    assert generation["model"] == OPENAI_MODEL_ID and generation["system"] == "agent"
    assert generation["agent_instructions_sha256"] == AGENT_INSTRUCTIONS_SHA256
    assert "system_prompt_sha256" not in generation and "cost_limit_usd" not in generation
    assert generation["budget"] == {"max_tool_calls": 8, "max_cost_per_question_usd": 0.5,
                                    "run_limit_usd": 25.0, "wallclock_s": 120.0}
    assert generation["final_turn_form"] == "allowed_tools"


def test_corpus_manifest_changes_with_any_corpus_file(tmp_path):
    corpus = build_project(tmp_path)
    before = agent_run.corpus_manifest_sha256(corpus)
    assert agent_run.corpus_manifest_sha256(corpus) == before
    (corpus / "code" / "payments.py").write_text("changed\n", encoding="utf-8")
    assert agent_run.corpus_manifest_sha256(corpus) != before


def test_every_question_runs_in_evaluation_mode(agent, monkeypatch):
    seen = []
    real = agent_run.run_question
    monkeypatch.setattr(agent_run, "run_question", lambda *a, **kw: seen.append(kw) or real(*a, **kw))
    agent_run.run_agent(final=False)
    assert len(seen) == 6
    assert all(kw["evaluation"] is True and kw["final_turn_form"] == "allowed_tools" for kw in seen)


# --- refusals before any API call -----------------------------------------------------------

def test_refuses_more_than_fifty_questions_before_any_api_call(agent):
    agent.golden = [question(f"Q{n}") for n in range(51)]
    with pytest.raises(SystemExit, match=r"51 questions × \$0.50 = \$25.50 exceeds the \$25.00"):
        agent_run.run_agent(final=False)
    assert "model" not in agent.calls and "OPENAI_API_KEY" not in agent.calls
    assert agent.written == {}


def test_fifty_questions_are_allowed(agent):
    agent.golden = [question(f"Q{n}") for n in range(50)]
    agent_run.run_agent(final=False)
    assert agent.written["payload"]["n_questions"] == 50
    assert agent.written["payload"]["config"]["generation"]["preflight"]["estimated_cost_usd_upper_bound"] == 25.0


def test_refuses_on_a_dirty_tree_before_anything_else(agent, monkeypatch):
    def dirty():
        raise DirtyTreeError("refusing to run: 1 uncommitted path(s)")

    monkeypatch.setattr(agent_run, "require_clean_tree", dirty)
    with pytest.raises(DirtyTreeError):
        agent_run.run_agent(final=False)
    assert agent.calls == [] and agent.written == {}


def test_final_runs_the_held_out_split_and_marks_it_before_the_first_question(agent):
    agent_run.run_agent(final=True)
    assert agent.final_loaded == [True]
    assert agent.written["payload"]["split"] == "held_out"
    assert (agent.reports / "run-agent" / agent_run.HELD_OUT_MARKER).is_file()


def test_tuning_run_writes_no_held_out_marker(agent):
    agent_run.run_agent(final=False)
    assert agent.final_loaded == [False]
    assert agent.written["payload"]["split"] == "tuning"
    assert not (agent.reports / "run-agent" / agent_run.HELD_OUT_MARKER).exists()


def test_refuses_a_second_held_out_run_after_a_finished_one(agent):
    (agent.results / "old-agent.json").write_text(json.dumps({"stage": "agent", "split": "held_out"}))
    (agent.results / "tuning-agent.json").write_text(json.dumps({"stage": "agent", "split": "tuning"}))
    (agent.results / "rag-run.json").write_text(json.dumps({"stage": "run", "split": "held_out"}))
    with pytest.raises(SystemExit, match=r"decision 27.*\['old-agent'\]"):
        agent_run.run_agent(final=True)
    assert agent.calls == ["clean"] and agent.final_loaded == [] and agent.written == {}


def test_refuses_a_second_held_out_run_after_a_started_one(agent):
    (agent.reports / "started-agent").mkdir(parents=True)
    (agent.reports / "started-agent" / agent_run.HELD_OUT_MARKER).touch()
    with pytest.raises(SystemExit, match=r"decision 27.*\['started-agent'\]"):
        agent_run.run_agent(final=True)
    assert agent.calls == ["clean"] and agent.final_loaded == [] and agent.written == {}


def test_held_out_runs_do_not_block_the_tuning_split(agent):
    (agent.results / "old-agent.json").write_text(json.dumps({"stage": "agent", "split": "held_out"}))
    agent_run.run_agent(final=False)
    assert agent.written["payload"]["split"] == "tuning"


# --- the existing judge and calibration read agent runs unchanged ---------------------------

def test_the_existing_judge_grades_only_validated_answers(agent, stage):  # noqa: F811
    agent_run.run_agent(final=False)
    source = stage.reports / "src-run" / "answers.jsonl"
    source.write_text((agent.reports / RUN / "answers.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    stage.monkeypatch.setattr(judge_stage, "load_golden", lambda final=False: GOLDEN)
    judge_stage.run_judge("src-run", closed_book=False, final=False)
    assert stage.judge.graded == ["Orders over 50 items raise [app/orders.py:5-7]."]
    outcomes = stage.written["payload"]["ids_by_outcome"]
    assert outcomes["correct"] == ["Q1"] and outcomes["abstained"] == ["Q2"]
    # Halted rows are not graded and never correct; compare-agent reclassifies them by reason.
    assert outcomes["generation_error"] == ["Q4", "Q5"]


def test_calibration_offers_only_validated_answers(agent, monkeypatch):
    agent_run.run_agent(final=False)
    monkeypatch.setattr(calibrate, "REPORTS_DIR", agent.reports)
    monkeypatch.setattr(calibrate, "load_golden", lambda final=False: GOLDEN)
    assert list(calibrate.eligible_rows(RUN)) == ["Q1"]


# --- CLI --------------------------------------------------------------------------------------

def test_cli_dispatches_system_agent(monkeypatch):
    seen = []
    monkeypatch.setattr(agent_run, "run_agent", seen.append)
    monkeypatch.setattr(sys, "argv", ["cite-and-seek", "eval", "run", "--system", "agent"])
    cli.main()
    assert seen == [False]


def test_cli_passes_final_to_the_agent_run(monkeypatch):
    seen = []
    monkeypatch.setattr(agent_run, "run_agent", seen.append)
    monkeypatch.setattr(sys, "argv", ["cite-and-seek", "eval", "run", "--system", "agent", "--final"])
    cli.main()
    assert seen == [True]


@pytest.mark.parametrize("extra", [["--prompt", "v03-relaxed"], ["--noise-control"], ["--closed-book"],
                                   ["--closed-book-knowledge"], ["--generator", "ollama"]])
def test_cli_refuses_rag_variant_flags_with_system_agent(monkeypatch, extra):
    monkeypatch.setattr(agent_run, "run_agent", lambda final: pytest.fail("must refuse"))
    monkeypatch.setattr(sys, "argv", ["cite-and-seek", "eval", "run", "--system", "agent", *extra])
    with pytest.raises(SystemExit, match="takes no RAG variant flags"):
        cli.main()


def test_cli_refuses_system_agent_with_regenerate(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["cite-and-seek", "eval", "run", "--regenerate-errors", RUN,
                                      "--system", "agent"])
    with pytest.raises(SystemExit, match="takes its configuration from the run"):
        cli.main()
