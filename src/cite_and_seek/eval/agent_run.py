"""`cite-and-seek eval run --system agent`: run the v2.0 agent over a golden split (decision 26).

Each question goes through `run_question(..., evaluation=True)` with a fresh ledger, policy, and budget
(agent contract). Answers are written to reports/runs/<run_id>/answers.jsonl in the shape the existing
judge and calibration read (`id`, `error`, `abstained`, `text`), and each question's trace to
reports/runs/<run_id>/traces/<id>/trace.jsonl (contract section 10, L14). `eval run
--regenerate-errors <run_id>` on an agent run regenerates its api_error questions alone. results/ gets aggregates,
question IDs, and per-question numbers only (L7, L15).

Terminal states map onto that shape as the owner decided (decision 26, plan question A):
- validated answer: `error` None, `abstained` False, `text` the answer with its citations mapped to
  source_path form (contract section 6), `answer_as_cited` the agent's own text;
- `abstain()`: `abstained` True, `text` None, `abstain_reason` the reason;
- halted: `error` "halted: <reason>", so the judge records it as not graded (never correct) without a
  judge request. Only `api_error` halts are infrastructure errors (`errors.ids`), remedied by
  regenerating those IDs alone; every other halt is an agent outcome.

The held-out run happens once (decision 27 and its held-out gate amendment): `--final` loads the held-out
split and is refused if any agent run on the held-out split already exists, finished (an agent results file
with split held_out) or started (a held-out marker in its reports folder, written before the first question).
"""

import hashlib
import json
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from cite_and_seek.agent import tools
from cite_and_seek.agent.budget import (MAX_COST_PER_QUESTION_USD, MAX_TOOL_CALLS, RUN_LIMIT_USD,
                                        WALLCLOCK_S, RunCostLimitError, check_run_limit)
from cite_and_seek.agent.loop import (AGENT_INSTRUCTIONS_SHA256, TOOL_SCHEMAS, OpenAIAgentModel, RunResult,
                                      run_question)
from cite_and_seek.agent.validator import Citation
from cite_and_seek.cli import DEFAULT_K
from cite_and_seek.eval import CORPUS_ROOT
from cite_and_seek.eval.answer_checks import CITATION
from cite_and_seek.eval.calibrate import labels_path
from cite_and_seek.eval.decision24 import flatten
from cite_and_seek.eval.golden import load_golden
from cite_and_seek.eval.owner_grade import grades_dir, judge_exists
from cite_and_seek.eval.prose_review import review_dir
from cite_and_seek.eval.run_stage import REGENERATION_ALLOWED_DIFFERENCES, fmt, require_env_key
from cite_and_seek.eval.runinfo import (REPORTS_DIR, RESULTS_DIR, new_run_id, require_clean_tree, run_config,
                                        sha256_text, write_results)
from cite_and_seek.eval.stats import proportion
from cite_and_seek.generation import (DEFAULT_PROMPT, PRICE_PER_MTOK, PROMPTS, GeneratorSetupError,
                                      generation_config)

STAGE = "agent"
FINAL_TURN_FORM = "allowed_tools"  # verified 2026-12-18 (contract section 1)
# RAG-only generation fields that do not describe the agent arm.
RAG_ONLY_FIELDS = ("system_prompt_name", "system_prompt_sha256", "cost_limit_usd")
HELD_OUT_MARKER = "held_out"  # empty file in reports/runs/<run_id>/, written before the first question
REFUSED_FINAL = ("refusing to run: the agent's held-out run happens once (decision 27), "
                 "and a held-out agent run already exists: {}")


def held_out_agent_runs() -> list[str]:
    """Agent runs on the held-out split, finished or started (decision 27 held-out gate amendment)."""
    found = set()
    for path in sorted(RESULTS_DIR.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict) and payload.get("stage") == STAGE and payload.get("split") == "held_out":
            found.add(path.stem)
    found.update(marker.parent.name for marker in REPORTS_DIR.glob(f"*/{HELD_OUT_MARKER}"))
    return sorted(found)


def make_model():
    return OpenAIAgentModel()


def make_retriever(corpus_root: Path):
    return tools.load_retriever(corpus_root)  # offline (contract section 1)


def corpus_manifest_sha256(root: Path) -> str:
    """SHA-256 over every non-hidden corpus file's path and bytes, sorted: what the agent's tools can see.

    Recorded so the api_error remedy can refuse if the corpus changed (it stands in for RAG's
    same-retrieved-chunks check, since the agent has no fixed retrieval)."""
    root = root.resolve()
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if any(part.startswith(".") for part in relative.parts) or not path.is_file():
            continue
        digest.update(relative.as_posix().encode("utf-8") + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).hexdigest().encode("ascii") + b"\n")
    return digest.hexdigest()


def agent_generation_config() -> dict:
    """The agent arm's pinned generation settings: decision 21's model settings plus the agent's own."""
    generation = {k: v for k, v in generation_config("openai", DEFAULT_PROMPT).items() if k not in RAG_ONLY_FIELDS}
    generation.update(
        system="agent",
        agent_instructions_sha256=AGENT_INSTRUCTIONS_SHA256,
        rules_source="v02 SYSTEM_PROMPT rules 1-4 restated for tools (agent contract section 1)",
        v02_system_prompt_sha256=sha256_text(PROMPTS[DEFAULT_PROMPT]),
        tool_schemas_sha256=sha256_text(json.dumps(TOOL_SCHEMAS, sort_keys=True)),
        tool_choice="required", parallel_tool_calls=False, final_turn_form=FINAL_TURN_FORM,
        budget={"max_tool_calls": MAX_TOOL_CALLS, "max_cost_per_question_usd": MAX_COST_PER_QUESTION_USD,
                "run_limit_usd": RUN_LIMIT_USD, "wallclock_s": WALLCLOCK_S},
        semantic_search_k=DEFAULT_K,
        offline_env={"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"},
    )
    return generation


def agent_run_extra() -> dict:
    """Run-level configuration beside `generation`; compared again by the api_error remedy."""
    return {"system": "agent", "k": DEFAULT_K, "corpus_manifest_sha256": corpus_manifest_sha256(CORPUS_ROOT)}


def preflight_record(n_questions: int) -> dict:
    return {"n_questions": n_questions, "max_cost_per_question_usd": MAX_COST_PER_QUESTION_USD,
            "estimated_cost_usd_upper_bound": round(n_questions * MAX_COST_PER_QUESTION_USD, 6),
            "run_limit_usd": RUN_LIMIT_USD,
            "check": "n_questions x max_cost_per_question_usd <= run_limit_usd, before any question"}


def judged_text(result: RunResult) -> str | None:
    """The validated answer with each inline citation in source_path form, as the judge and reports use
    for both arms (contract section 6). The validator guarantees every inline citation is in its list."""
    if result.answer is None:
        return None
    to_source = dict(zip(result.citations, result.source_citations))

    def replace(match) -> str:
        source = to_source[Citation(match.group(1), int(match.group(2)), int(match.group(3)))]
        return f"[{source.path}:{source.start}-{source.end}]"

    return CITATION.sub(replace, result.answer)


def answer_row(q, result: RunResult, latency_s: float, trace: str) -> dict:
    """One answers.jsonl row: the judge/calibration fields first, then the agent's records."""
    halted = result.state == "halted"
    models = list(result.response_models)
    return {
        "id": q.id, "answerable": q.answerable,
        "error": f"halted: {result.halt_reason}" if halted else None,
        "abstained": result.state == "abstained",
        "text": judged_text(result),  # what the judge and calibration read
        "answer_as_cited": result.answer,  # the agent's own text, corpus-relative citations
        "state": result.state, "halt_reason": result.halt_reason, "abstain_reason": result.abstain_reason,
        "citations": [f"{c.path}:{c.start}-{c.end}" for c in result.citations],
        "source_citations": [f"{c.path}:{c.start}-{c.end}" for c in result.source_citations],
        "model": models[0] if len(models) == 1 else None, "response_models": models,
        "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
        "cached_input_tokens": result.cached_input_tokens, "reasoning_tokens": result.reasoning_tokens,
        "cost_usd": result.cost_usd, "latency_s": latency_s, "steps": result.steps,
        "tool_calls": result.tool_calls, "refusals": result.refusals,
        "files_read": list(result.files_read), "files_grep_hit": list(result.files_grep_hit),
        "files_search_hit": list(result.files_search_hit),
        "validation_errors": [list(codes) for codes in result.validation_errors],
        "trace": trace,
    }


def run_one(q, model, retriever, detail_dir: Path, trace_rel: str | None = None) -> dict:
    trace_rel = trace_rel or f"traces/{q.id}"
    start = time.perf_counter()
    result = run_question(q.question, model=model, corpus_root=CORPUS_ROOT, retriever=retriever,
                          trace_dir=detail_dir / trace_rel, final_turn_form=FINAL_TURN_FORM, evaluation=True)
    return answer_row(q, result, time.perf_counter() - start, f"{trace_rel}/trace.jsonl")


def run_agent(final: bool) -> None:
    require_clean_tree()
    if final and (existing := held_out_agent_runs()):
        sys.exit(REFUSED_FINAL.format(existing))
    questions = load_golden(final=final)
    try:
        check_run_limit(len(questions))  # before any API call
    except RunCostLimitError as error:
        sys.exit(f"refusing to run: {error}")
    require_env_key("OPENAI_API_KEY")
    try:
        model = make_model()
    except GeneratorSetupError as error:
        sys.exit(str(error))
    retriever = make_retriever(CORPUS_ROOT)
    generation = {**agent_generation_config(), "preflight": preflight_record(len(questions))}
    extra = agent_run_extra()
    run_id = new_run_id(STAGE)
    detail_dir = REPORTS_DIR / run_id
    detail_dir.mkdir(parents=True, exist_ok=True)
    if final:
        (detail_dir / HELD_OUT_MARKER).touch()

    rows = []
    with (detail_dir / "answers.jsonl").open("w", encoding="utf-8") as handle:
        for n, q in enumerate(questions, start=1):
            row = run_one(q, model, retriever, detail_dir)
            rows.append(row)
            handle.write(json.dumps(row) + "\n")
            handle.flush()
            # Progress: ID, state, and numbers only (L7).
            print(f"  [{n}/{len(questions)}] {q.id}: {row['state']}"
                  + (f" ({row['halt_reason']})" if row["halt_reason"] else "")
                  + f", {row['steps']} steps, ${row['cost_usd']:.4f}", flush=True)

    generation["response_models"] = sorted({m for r in rows for m in r["response_models"]})
    price = PRICE_PER_MTOK["openai"]
    payload = {"run_id": run_id, "stage": STAGE, "split": "held_out" if final else "tuning",
               "config": run_config(generation=generation, price_per_mtok_usd=price, **extra),
               **summarize(rows)}
    path = write_results(run_id, payload)
    print_summary(payload)
    print(f"wrote {path}; answers and traces in reports/runs/{run_id}/")


def config_differences(recorded: dict, current: dict) -> list[str]:
    old, new = flatten(recorded), flatten(current)
    return sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k)
                  and not any(k == a or (a.endswith(".") and k.startswith(a))
                              for a in REGENERATION_ALLOWED_DIFFERENCES))


def regenerate_api_errors(run_id: str) -> None:
    """Regenerate only an agent run's api_error question IDs, with identical configuration (decision 26,
    as decision 24's amendment allows). Every other halt is an agent outcome and is never regenerated."""
    commit = require_clean_tree()
    result_path = RESULTS_DIR / f"{run_id}.json"
    if not result_path.is_file():
        sys.exit(f"refusing to regenerate: no results/{run_id}.json")
    payload = json.loads(result_path.read_text(encoding="utf-8"))
    if payload.get("stage") != STAGE:
        sys.exit(f"refusing to regenerate: {run_id} is not an agent run")
    errored = payload["errors"]["ids"]  # api_error only
    if not errored:
        sys.exit(f"refusing to regenerate: {run_id} has no api_error questions")
    if grades_dir(run_id).exists() or labels_path(run_id).exists() or review_dir(run_id).exists():
        sys.exit(f"refusing to regenerate: owner grading has started on {run_id}")
    if judge_exists(run_id):
        sys.exit(f"refusing to regenerate: a judge run on {run_id} already exists")
    price = PRICE_PER_MTOK["openai"]
    current = run_config(generation=agent_generation_config(), price_per_mtok_usd=price, **agent_run_extra())
    diffs = config_differences(payload["config"], current)
    if diffs:
        sys.exit(f"refusing to regenerate: configuration differs from {run_id} in {diffs}")
    try:
        check_run_limit(len(errored))
    except RunCostLimitError as error:
        sys.exit(f"refusing to regenerate: {error}")

    answers_path = REPORTS_DIR / run_id / "answers.jsonl"
    lines = answers_path.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines]
    golden = {q.id: q for q in load_golden(final=payload["split"] == "held_out")}
    require_env_key("OPENAI_API_KEY")
    try:
        model = make_model()
    except GeneratorSetupError as error:
        sys.exit(str(error))
    retriever = make_retriever(CORPUS_ROOT)
    history = payload.get("regenerations", [])
    attempt = len(history) + 1
    regenerated = {}
    for qid in [r["id"] for r in rows if r["id"] in errored]:
        # A fresh trace beside the original, which is kept.
        regenerated[qid] = run_one(golden[qid], model, retriever, answers_path.parent,
                                   trace_rel=f"traces/{qid}/regen-{attempt}")
        print(f"  {qid}: {regenerated[qid]['state']}"
              + (f" ({regenerated[qid]['halt_reason']})" if regenerated[qid]["halt_reason"] else ""), flush=True)
    side_file = answers_path.parent / f"regenerated_from_{attempt}.jsonl"
    side_file.write_text("".join(line + "\n" for line, row in zip(lines, rows) if row["id"] in errored),
                         encoding="utf-8")
    # Untouched rows keep their original bytes; only the api_error rows are replaced.
    answers_path.write_text("".join(
        (json.dumps(regenerated[row["id"]]) if row["id"] in regenerated else line) + "\n"
        for line, row in zip(lines, rows)), encoding="utf-8")
    rows = [regenerated.get(row["id"], row) for row in rows]
    summary = summarize(rows)
    payload.update(summary)
    payload["config"]["generation"]["response_models"] = sorted({m for r in rows for m in r["response_models"]})
    payload["regenerations"] = [*history, {
        "utc": datetime.now(UTC).isoformat(timespec="seconds"), "git_commit": commit,
        "ids": sorted(errored), "still_errored": summary["errors"]["ids"],
        "preflight": preflight_record(len(errored)), "original_rows": side_file.name}]
    path = write_results(run_id, payload)
    print_summary(payload)
    print(f"regenerated {sorted(errored)} in {run_id}; still api_error: {summary['errors']['ids']}; wrote {path}")


def _code_counts(rows: list[dict]) -> dict[str, int]:
    """Failed validation attempts per verdict code, over the run."""
    counts: dict[str, int] = {}
    for r in rows:
        for codes in r.get("validation_errors", []):
            for code in codes:
                counts[code] = counts.get(code, 0) + 1
    return dict(sorted(counts.items()))


def _latency(values: list[float]) -> dict:
    values = sorted(values)
    return {"mean": statistics.mean(values) if values else None,
            "median": statistics.median(values) if values else None,
            "p90": values[int(0.9 * (len(values) - 1))] if values else None}


def summarize(rows: list[dict]) -> dict:
    """Aggregates, IDs, and per-question numbers. api_error rows are infrastructure errors and are left
    out of the rates, as generation errors are for RAG runs; every other halt stays in."""
    api_errors = [r for r in rows if r["halt_reason"] == "api_error"]
    done = [r for r in rows if r["halt_reason"] != "api_error"]
    answerable = [r for r in done if r["answerable"]]
    unanswerable = [r for r in done if not r["answerable"]]
    answered = [r for r in done if r["state"] == "answered"]
    halted = [r for r in done if r["state"] == "halted"]
    by_reason: dict[str, list[str]] = {}
    for r in [*halted, *api_errors]:
        by_reason.setdefault(r["halt_reason"], []).append(r["id"])
    citations = sum(len(r["citations"]) for r in answered)
    tool_totals: dict[str, int] = {}
    for r in rows:
        for name, count in r["tool_calls"].items():
            tool_totals[name] = tool_totals.get(name, 0) + count
    total_cost = sum(r["cost_usd"] for r in rows)
    return {
        "n_questions": len(rows),
        # api_error only: the halts the remedy may regenerate (decision 26).
        "errors": {"count": len(api_errors), "ids": sorted(r["id"] for r in api_errors)},
        "halted": {"count": len(halted) + len(api_errors),
                   "by_reason": {k: sorted(v) for k, v in sorted(by_reason.items())}},
        "metrics": {
            # Only abstain() is an abstention; a halted run is neither (contract section 7).
            "correct_abstention": proportion(sum(r["abstained"] for r in unanswerable), len(unanswerable)),
            "false_abstention": proportion(sum(r["abstained"] for r in answerable), len(answerable)),
            "validated_answer": proportion(len(answered), len(done)),
            "halted_excluding_api_error": proportion(len(halted), len(done)),
            # Every citation of a validated answer lies in a read range of the ledger (contract section 8).
            "citation_validity": {**proportion(citations, citations),
                                  "method": "validator: each citation inside a ledger read range"},
        },
        "ids": {
            "false_abstention": sorted(r["id"] for r in answerable if r["abstained"]),
            "missed_abstention": sorted(r["id"] for r in unanswerable if not r["abstained"]),
            "answered": sorted(r["id"] for r in answered),
        },
        "tool_calls": dict(sorted(tool_totals.items())),
        "validation_error_codes": _code_counts(rows),
        "per_question": [
            {"id": r["id"], "answerable": r["answerable"], "state": r["state"], "halt_reason": r["halt_reason"],
             "steps": r["steps"], "tool_calls": r["tool_calls"], "refusals": r["refusals"],
             # Validator verdict codes (format, not_read, unmapped_path) of each failed attempt: codes only.
             "validation_errors": r.get("validation_errors", []),
             "cost_usd": round(r["cost_usd"], 8), "latency_s": round(r["latency_s"], 3)}
            for r in rows],
        "usage": {
            "input_tokens": sum(r["input_tokens"] for r in rows),
            "output_tokens": sum(r["output_tokens"] for r in rows),
            "cached_input_tokens": sum(r["cached_input_tokens"] for r in rows),
            "reasoning_tokens": sum(r["reasoning_tokens"] for r in rows),
            "cost_usd": round(total_cost, 6),
            "scope": "every model call of every question, api_error questions included (all were billed)",
        },
        "latency_s": {**_latency([r["latency_s"] for r in rows]),
                      "scope": "run_question wall clock per question: model calls, tools, and backoff"},
        "steps": _latency([r["steps"] for r in rows]),
    }


def print_summary(payload: dict) -> None:
    m, ids = payload["metrics"], payload["ids"]
    print(f"agent run {payload['run_id']}: {payload['n_questions']} questions ({payload['split']}), "
          f"{payload['errors']['count']} api errors {payload['errors']['ids']}")
    print(f"validated answers:                 {fmt(m['validated_answer'])}")
    print(f"correct abstention (unanswerable): {fmt(m['correct_abstention'])}  missed: {ids['missed_abstention']}")
    print(f"false abstention (answerable):     {fmt(m['false_abstention'])}  ids: {ids['false_abstention']}")
    print(f"halted by reason:                  {payload['halted']['by_reason']}")
    print(f"tool calls:                        {payload['tool_calls']}")
    u, lat = payload["usage"], payload["latency_s"]
    print(f"tokens: in {u['input_tokens']} / out {u['output_tokens']}; cost ${u['cost_usd']:.4f}")
    if lat["mean"] is not None:
        print(f"latency per question: mean {lat['mean']:.2f}s, median {lat['median']:.2f}s, p90 {lat['p90']:.2f}s")
