"""Judge token counts, cost, and upper-bound check (decision 14, judge-cost amendment): synthetic only."""

import json
from datetime import date
from types import SimpleNamespace

import httpx
import pytest

from cite_and_seek.eval import judge as judge_module
from cite_and_seek.eval import judge_stage
from cite_and_seek.eval.golden import GoldenQuestion
from cite_and_seek.eval.judge import (JUDGE_PRICES, GeminiJudge, JudgeError, JudgeUsage, Verdict,
                                      judge_cost_usd, price_for, upper_bound_usd)

DEC_2026, JAN_2027 = JUDGE_PRICES


def test_price_rows_cover_every_date_and_cite_the_official_page():
    assert price_for(date(2026, 12, 16)) is DEC_2026
    assert price_for(date(2026, 12, 31)) is DEC_2026
    assert price_for(date(2027, 1, 1)) is JAN_2027
    assert price_for(date(2030, 6, 1)) is JAN_2027
    for row in JUDGE_PRICES:
        assert row["source_url"] == "https://ai.google.dev/gemini-api/docs/pricing"
        assert row["accessed"] == "2026-12-16"


def test_cost_prices_cached_input_and_bills_thinking_as_output():
    usage = JudgeUsage(prompt_tokens=1000, cached_tokens=200, output_tokens=50, thoughts_tokens=150)
    # 800 uncached x 0.75 + 200 cached x 0.075 + (50 + 150) output x 3.75, per million.
    assert judge_cost_usd(usage, DEC_2026) == pytest.approx((600 + 15 + 750) / 1e6)
    assert judge_cost_usd(usage, JAN_2027) == pytest.approx(2 * (600 + 15 + 750) / 1e6)


def test_upper_bound_is_uncached_input_plus_maximum_output_per_request():
    assert upper_bound_usd([100, 200], 1000, DEC_2026) == pytest.approx((300 * 0.75 + 2000 * 3.75) / 1e6)


# --- GeminiJudge against a fake client -------------------------------------------------------

def response(text: str, prompt=120, cached=None, output=15, thoughts=40):
    meta = SimpleNamespace(prompt_token_count=prompt, cached_content_token_count=cached,
                           candidates_token_count=output, thoughts_token_count=thoughts)
    return SimpleNamespace(text=text, usage_metadata=meta)


def fake_client(*outcomes):
    """generate_content returns or raises each outcome in turn."""
    queue = list(outcomes)

    def generate_content(**kwargs):
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    models = SimpleNamespace(
        generate_content=generate_content,
        count_tokens=lambda model, contents: SimpleNamespace(total_tokens=len(contents.split())),
        get=lambda model: SimpleNamespace(output_token_limit=65536))
    return SimpleNamespace(models=models), queue


def test_grade_attaches_usage_and_treats_missing_counts_as_zero():
    client, _ = fake_client(response('{"label": "correct", "reason": "ok"}', thoughts=None))
    verdict = GeminiJudge(client).grade("q", "ref", ("f",), "cand")
    assert (verdict.label, verdict.reason) == ("correct", "ok")
    assert verdict.usage == JudgeUsage(prompt_tokens=120, cached_tokens=0, output_tokens=15, thoughts_tokens=0)


def test_retried_request_adds_no_usage(monkeypatch):
    monkeypatch.setattr(judge_module.time, "sleep", lambda s: None)
    client, queue = fake_client(httpx.TimeoutException("slow"), response('{"label": "partial", "reason": "r"}'))
    verdict = GeminiJudge(client).grade("q", "ref", ("f",), "cand")
    assert queue == [] and verdict.usage.prompt_tokens == 120


def test_unparseable_but_billed_response_keeps_its_usage():
    client, _ = fake_client(response("not json"))
    with pytest.raises(JudgeError) as caught:
        GeminiJudge(client).grade("q", "ref", ("f",), "cand")
    assert caught.value.usage.thoughts_tokens == 40


def test_token_count_and_output_limit_come_from_the_api():
    client, _ = fake_client()
    judge = GeminiJudge(client)
    assert judge.count_input_tokens("three word text") == 3
    assert judge.output_token_limit() == 65536


# --- judge stage: pre-flight, per-request records, totals -------------------------------------

def question(qid: str, answerable: bool = True) -> GoldenQuestion:
    return GoldenQuestion(id=qid, question=f"question {qid}", category="c", difficulty="d",
                          answerable=answerable, expected_sources=(), source_type="code",
                          expected_facts=("fact",), ground_truth_answer="reference")


GOLDEN = [question("Q1"), question("Q2"), question("Q3", answerable=False), question("Q4"), question("Q5")]
ANSWERS = [
    {"id": "Q1", "error": None, "abstained": False, "text": "answer one"},
    {"id": "Q2", "error": None, "abstained": True, "text": "ABSTAIN: missing."},
    {"id": "Q3", "error": None, "abstained": True, "text": "ABSTAIN: missing."},
    {"id": "Q4", "error": "stop_reason=length"},
    {"id": "Q5", "error": None, "abstained": False, "text": "answer five"},
]
USAGE = JudgeUsage(prompt_tokens=300, cached_tokens=0, output_tokens=20, thoughts_tokens=80)


class FakeJudge:
    output_limit = 65536

    def __init__(self):
        self.graded = []

    def grade(self, question, reference, facts, candidate):
        self.graded.append(candidate)
        return Verdict("correct", "synthetic reason", USAGE)

    def count_input_tokens(self, text):
        return 250

    def output_token_limit(self):
        return self.output_limit


@pytest.fixture
def stage(tmp_path, monkeypatch):
    reports = tmp_path / "reports" / "runs"
    (reports / "src-run").mkdir(parents=True)
    (reports / "src-run" / "answers.jsonl").write_text(
        "".join(json.dumps(a) + "\n" for a in ANSWERS), encoding="utf-8")
    written = {}
    fake = FakeJudge()
    for name, value in {
        "REPORTS_DIR": reports, "RESULTS_DIR": tmp_path / "results",
        "require_clean_tree": lambda: "abc", "require_env_key": lambda name: None,
        "load_golden": lambda final=False: GOLDEN, "GeminiJudge": lambda: fake,
        "new_run_id": lambda stage: "judge-run", "run_config": lambda **kw: kw,
        "write_results": lambda run_id, payload: written.setdefault("payload", payload) and run_id,
        "today_utc": lambda: date(2026, 12, 16),
    }.items():
        monkeypatch.setattr(judge_stage, name, value)
    return SimpleNamespace(reports=reports, written=written, judge=fake, monkeypatch=monkeypatch)


def judgments(stage) -> dict[str, dict]:
    path = stage.reports / "judge-run" / "judgments.jsonl"
    return {r["id"]: r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())}


def test_bound_over_limit_exits_before_any_judge_request(stage):
    stage.judge.output_limit = 3_000_000  # 2 requests x 3M x $3.75/M = $22.50 > $20
    with pytest.raises(SystemExit, match="exceeds the \\$20.00 limit"):
        judge_stage.run_judge("src-run", closed_book=False, final=False)
    assert stage.judge.graded == []
    assert not (stage.reports / "judge-run").exists()


def test_records_usage_and_cost_per_request_and_totals(stage):
    judge_stage.run_judge("src-run", closed_book=False, final=False)
    rows = judgments(stage)
    cost = judge_cost_usd(USAGE, DEC_2026)
    assert rows["Q1"]["call"] == {"usage": {"prompt_tokens": 300, "cached_tokens": 0, "output_tokens": 20,
                                            "thoughts_tokens": 80},
                                  "price_id": "through-2026-12-31", "cost_usd": cost}
    assert "call" not in rows["Q2"] and "call" not in rows["Q4"]  # abstained, generation error: no request
    payload = stage.written["payload"]
    assert payload["cost"] == {"requests": 2, "requests_with_usage": 2, "superseded_judge_error_requests": 0,
                               "cost_complete": True,
                               "prompt_tokens": 600, "cached_tokens": 0, "output_tokens": 40,
                               "thoughts_tokens": 160, "usd": round(2 * cost, 6),
                               "price_ids": ["through-2026-12-31"]}
    pre = payload["preflight"]
    assert (pre["requests"], pre["max_input_tokens"], pre["output_token_limit"]) == (2, 500, 65536)
    assert pre["estimated_cost_usd_upper_bound"] == round(upper_bound_usd([500, 500], 65536, DEC_2026), 6)
    assert payload["config"]["judge"]["cost_limit_usd"] == 20.0
    assert payload["config"]["judge"]["price_table_usd_per_mtok"] == list(JUDGE_PRICES)


def test_requests_on_or_after_2027_use_the_2027_prices(stage):
    stage.monkeypatch.setattr(judge_stage, "today_utc", lambda: date(2027, 1, 1))
    judge_stage.run_judge("src-run", closed_book=False, final=False)
    assert judgments(stage)["Q1"]["call"]["price_id"] == "from-2027-01-01"
    assert stage.written["payload"]["preflight"]["price_id"] == "from-2027-01-01"


def test_resume_over_rows_without_usage_marks_cost_incomplete(stage):
    run_dir = stage.reports / "judge-run"
    run_dir.mkdir()
    (run_dir / "judge_meta.json").write_text(json.dumps(judge_stage.judge_identity("src-run")),
                                             encoding="utf-8")
    # A row judged before cost tracking existed: no "call" field.
    (run_dir / "judgments.jsonl").write_text(
        json.dumps({"id": "Q1", "outcome": "partial", "reason": "old"}) + "\n", encoding="utf-8")
    judge_stage.run_judge(None, closed_book=False, final=False, resume="judge-run")
    assert stage.judge.graded == ["answer five"]
    cost = stage.written["payload"]["cost"]
    assert (cost["requests"], cost["requests_with_usage"], cost["cost_complete"]) == (2, 1, False)
    assert stage.written["payload"]["preflight"]["requests"] == 1


def test_resume_identity_is_unchanged_by_cost_tracking():
    assert set(judge_stage.judge_identity("x")) == {"source_run_id", "model", "temperature",
                                                     "system_prompt_sha256"}
