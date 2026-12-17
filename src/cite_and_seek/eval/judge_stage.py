"""`cite-and-seek eval judge`: grade a saved run's answers with the LLM judge (decisions 14, 18).

Reads reports/runs/<source_run>/answers.jsonl; never regenerates answers.
Only answerable questions are graded. Abstentions and generation errors are
counted as outcomes, not judged. Every judge-based number is uncalibrated in
v0.2 (sprint deviation). Judge reasons go to reports/ only (L7, L15).
"""

import json
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from cite_and_seek.eval.golden import load_golden
from cite_and_seek.eval.judge import (JUDGE_COST_LIMIT_USD, JUDGE_MODEL_ID, JUDGE_PRICES,
                                      JUDGE_SYSTEM_PROMPT, JUDGE_TEMPERATURE, LABELS, GeminiJudge,
                                      Judge, JudgeError, build_judge_message, judge_cost_usd,
                                      price_for, upper_bound_usd)
from cite_and_seek.eval.run_stage import require_env_key
from cite_and_seek.eval.runinfo import (REPORTS_DIR, RESULTS_DIR, new_run_id, require_clean_tree,
                                        run_config, sha256_text, write_results)
from cite_and_seek.eval.stats import newcombe_paired, proportion

CALIBRATION = "uncalibrated"
OUTCOMES = (*LABELS, "abstained", "generation_error", "judge_error")


def latest_run_id(stage: str) -> str:
    runs = sorted(RESULTS_DIR.glob(f"*-{stage}-*.json"))
    if not runs:
        sys.exit(f"no results/*-{stage}-*.json to judge")
    return json.loads(runs[-1].read_text(encoding="utf-8"))["run_id"]


def source_stage(source_run: str) -> str | None:
    path = RESULTS_DIR / f"{source_run}.json"
    return json.loads(path.read_text(encoding="utf-8"))["stage"] if path.is_file() else None


def source_generation(source_run: str) -> dict | None:
    path = RESULTS_DIR / f"{source_run}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))["config"]["generation"]


def judge_identity(source_run: str) -> dict:
    """What must match for a resumed run to stay one consistent judgment."""
    return {"source_run_id": source_run, "model": JUDGE_MODEL_ID,
            "temperature": JUDGE_TEMPERATURE, "system_prompt_sha256": sha256_text(JUDGE_SYSTEM_PROMPT)}


def today_utc():
    return datetime.now(UTC).date()


def judge_preflight(judge: Judge, pending: list[tuple[dict, object]]) -> dict:
    """Upper-bound cost of the requests this run will send; exits before any if over the limit.

    Input is counted per message with the system prompt counted once as text and added,
    because the Gemini API's count_tokens rejects system_instruction: an estimate, not an
    exact count. Output is bounded by the model's maximum, since the judge sets no cap.
    """
    price = price_for(today_utc())
    result = {"requests": len(pending), "price_id": price["id"], "cost_limit_usd": JUDGE_COST_LIMIT_USD,
              "input_count_method": "count_tokens on each judge message, plus the system prompt "
                                    "counted once as text (estimate)"}
    if not pending:
        return {**result, "estimated_cost_usd_upper_bound": 0.0}
    system_tokens = judge.count_input_tokens(JUDGE_SYSTEM_PROMPT)
    counts = [judge.count_input_tokens(build_judge_message(
        q.question, q.ground_truth_answer, q.expected_facts, row["text"])) + system_tokens
        for row, q in pending]
    output_limit = judge.output_token_limit()
    bound = upper_bound_usd(counts, output_limit, price)
    result.update(system_prompt_tokens=system_tokens, max_input_tokens=max(counts),
                  input_tokens_estimate=sum(counts), output_token_limit=output_limit,
                  estimated_cost_usd_upper_bound=round(bound, 6))
    if bound > JUDGE_COST_LIMIT_USD:
        sys.exit(f"judge upper-bound cost ${bound:.2f} for {len(pending)} requests exceeds the "
                 f"${JUDGE_COST_LIMIT_USD:.2f} limit (decision 14); no judge request sent")
    return result


def cost_summary(calls: dict[str, dict | None], superseded: list[dict | None] = ()) -> dict:
    """Totals over judge requests, including superseded judge_error attempts (they were billed).

    cost_complete is false if any request has no usage recorded.
    """
    every = [*calls.values(), *superseded]
    recorded = [c for c in every if c]
    totals = {key: sum(c["usage"][key] for c in recorded)
              for key in ("prompt_tokens", "cached_tokens", "output_tokens", "thoughts_tokens")}
    return {"requests": len(every), "requests_with_usage": len(recorded),
            "superseded_judge_error_requests": len(superseded),
            "cost_complete": len(recorded) == len(every), **totals,
            "usd": round(sum(c["cost_usd"] for c in recorded), 6),
            "price_ids": sorted({c["price_id"] for c in recorded})}


def run_judge(source_run: str | None, closed_book: bool, final: bool,
              resume: str | None = None, knowledge: bool = False) -> None:
    require_clean_tree()
    require_env_key("GEMINI_API_KEY")
    if resume:
        meta = json.loads((REPORTS_DIR / resume / "judge_meta.json").read_text(encoding="utf-8"))
        source_run = meta["source_run_id"]
        if meta != judge_identity(source_run):
            sys.exit(f"cannot resume {resume}: judge model, temperature, or prompt changed")
    source_run = source_run or latest_run_id(
        "knowledge" if knowledge else "closedbook" if closed_book else "run")
    answers_path = REPORTS_DIR / source_run / "answers.jsonl"
    if not answers_path.is_file():
        sys.exit(f"no answers for {source_run} in reports/runs/")
    rows = [json.loads(line) for line in answers_path.read_text(encoding="utf-8").splitlines()]
    golden = {q.id: q for q in load_golden(final=final)}
    if {r["id"] for r in rows} != golden.keys():
        sys.exit(f"{source_run} does not cover exactly the selected split")

    n_answerable = sum(q.answerable for q in golden.values())
    judge = GeminiJudge()
    run_id = resume or new_run_id("judge")
    detail_dir = REPORTS_DIR / run_id
    judgments_path = detail_dir / "judgments.jsonl"
    outcomes: dict[str, str] = {}
    # Per judge request: usage, cost, and price row, or None if not recorded (older rows).
    calls: dict[str, dict | None] = {}
    # Billed attempts that ended in judge_error and are re-judged on resume (decision 24 amendment).
    superseded: list[dict | None] = []
    if resume:
        # Keep what the interrupted run already judged (e.g. stopped by a free-tier quota).
        # The latest row per ID wins, so a re-judged answer replaces its judge_error row.
        latest = {}
        for line in judgments_path.read_text(encoding="utf-8").splitlines():
            done = json.loads(line)
            if done["id"] in latest and latest[done["id"]]["outcome"] == "judge_error":
                superseded.append(latest[done["id"]].get("call"))
            latest[done["id"]] = done
        for qid, done in latest.items():
            if done["outcome"] == "judge_error":
                superseded.append(done.get("call"))  # still to do: re-judged below
                continue
            outcomes[qid] = done["outcome"]
            if done["outcome"] in LABELS:
                calls[qid] = done.get("call")

    pending = [(row, golden[row["id"]]) for row in rows
               if golden[row["id"]].answerable and row["id"] not in outcomes
               and not row["error"] and not row["abstained"]]
    preflight = judge_preflight(judge, pending)
    print(f"judge run {run_id} on {source_run} with {JUDGE_MODEL_ID} "
          f"(resume with --resume {run_id}); {len(pending)} requests, upper-bound cost "
          f"${preflight['estimated_cost_usd_upper_bound']:.2f} (limit ${JUDGE_COST_LIMIT_USD:.2f})",
          flush=True)
    detail_dir.mkdir(parents=True, exist_ok=True)
    if resume:
        print(f"resuming {run_id}: {len(outcomes)} already judged", flush=True)
    else:
        (detail_dir / "judge_meta.json").write_text(
            json.dumps(judge_identity(source_run)), encoding="utf-8")
    with judgments_path.open("a" if resume else "w", encoding="utf-8") as handle:
        for row in rows:
            q = golden[row["id"]]
            if not q.answerable or q.id in outcomes:
                continue
            reason, record = None, {}
            if row["error"]:
                outcome = "generation_error"
            elif row["abstained"]:
                outcome = "abstained"
            else:
                try:
                    verdict = judge.grade(q.question, q.ground_truth_answer, q.expected_facts,
                                          row["text"])
                    outcome, reason, usage = verdict.label, verdict.reason, verdict.usage
                except JudgeError as error:
                    outcome, reason, usage = "judge_error", str(error), error.usage
                # Priced on the request's own UTC date, so a run across a price change is exact.
                price = price_for(today_utc())
                call = usage and {"usage": asdict(usage), "price_id": price["id"],
                                  "cost_usd": judge_cost_usd(usage, price)}
                calls[q.id] = call
                record = {"call": call}
            outcomes[q.id] = outcome
            handle.write(json.dumps({"id": q.id, "outcome": outcome, "reason": reason, **record}) + "\n")
            handle.flush()
            # Progress: ID and label only (L7).
            print(f"  [{len(outcomes)}/{n_answerable}] {q.id}: {outcome}", flush=True)

    n = len(outcomes)
    judged = [o for o in outcomes.values() if o in LABELS]
    payload = {
        "run_id": run_id,
        "stage": "judge",
        "source_run_id": source_run,
        "source_closed_book": closed_book or knowledge,
        "source_stage": source_stage(source_run),
        "split": "held_out" if final else "tuning",
        "calibration": CALIBRATION,
        # The judged answers' generator, not the code default (source runs may predate decision 20).
        "config": run_config(generation=source_generation(source_run), judge={"model": JUDGE_MODEL_ID, "temperature": JUDGE_TEMPERATURE,
                                    "response": "json_schema",
                                    "system_prompt_sha256": sha256_text(JUDGE_SYSTEM_PROMPT),
                                    "inputs": "question, ground_truth_answer, expected_facts, candidate",
                                    "price_table_usd_per_mtok": list(JUDGE_PRICES),
                                    "cost_limit_usd": JUDGE_COST_LIMIT_USD}),
        "preflight": preflight,
        "cost": cost_summary(calls, superseded),
        "n_answerable": n,
        "metrics": {
            # End to end: every answerable question counts; abstentions and errors are not correct.
            "correct_over_answerable": proportion(sum(o == "correct" for o in outcomes.values()), n),
            "correct_or_partial_over_answerable": proportion(
                sum(o in ("correct", "partial") for o in outcomes.values()), n),
            # Among answers the judge actually graded.
            "label_share_of_judged": {label: proportion(judged.count(label), len(judged))
                                      for label in LABELS},
        },
        "outcome_counts": {o: sum(v == o for v in outcomes.values()) for o in OUTCOMES},
        "ids_by_outcome": {o: sorted(i for i, v in outcomes.items() if v == o) for o in OUTCOMES},
    }
    path = write_results(run_id, payload)
    print_summary(payload)
    print(f"wrote {path}; judge reasons in reports/runs/{run_id}/judgments.jsonl")


def fmt(metric: dict) -> str:
    rate = "n/a" if metric["rate"] is None else f"{metric['rate']:.3f}"
    return f"{metric['count']}/{metric['n']} = {rate} [{metric['ci95'][0]:.2f}, {metric['ci95'][1]:.2f}]"


def print_summary(payload: dict) -> None:
    m = payload["metrics"]
    print(f"run {payload['run_id']} ({payload['calibration']} judge {JUDGE_MODEL_ID}) "
          f"on {payload['source_run_id']}: {payload['n_answerable']} answerable questions")
    print(f"correct (of all answerable):            {fmt(m['correct_over_answerable'])}")
    print(f"correct or partial (of all answerable): {fmt(m['correct_or_partial_over_answerable'])}")
    for label in LABELS:
        print(f"  {label:9} share of judged:           {fmt(m['label_share_of_judged'][label])}")
    print(f"outcomes: {payload['outcome_counts']}")
    if "cost" in payload:
        c = payload["cost"]
        print(f"judge cost: ${c['usd']:.4f} over {c['requests']} requests ({c['prompt_tokens']} input, "
              f"{c['output_tokens']} output, {c['thoughts_tokens']} thinking tokens)"
              + ("" if c["cost_complete"] else f"; incomplete: {c['requests_with_usage']} with usage"))
    for outcome in ("incorrect", "judge_error", "generation_error"):
        if payload["ids_by_outcome"][outcome]:
            print(f"  {outcome} ids: {payload['ids_by_outcome'][outcome]}")


def rag_gain(rag_judge: dict, closed_judge: dict) -> dict:
    """Paired comparison on the same answerable questions (L13)."""
    def correct_ids(payload: dict) -> set[str]:
        return set(payload["ids_by_outcome"]["correct"])

    ids = sorted({i for ids in rag_judge["ids_by_outcome"].values() for i in ids})
    rag, closed = correct_ids(rag_judge), correct_ids(closed_judge)
    both = len(rag & closed)
    only_rag, only_closed = len(rag - closed), len(closed - rag)
    neither = len(ids) - both - only_rag - only_closed
    return {
        "n": len(ids),
        "rag_correct": proportion(len(rag), len(ids)),
        "closed_book_correct": proportion(len(closed), len(ids)),
        "difference": newcombe_paired(both, only_rag, only_closed, neither),
        "only_rag_correct": len(rag - closed),
        "only_closed_book_correct": len(closed - rag),
        "calibration": CALIBRATION,
    }


def load_results(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))
