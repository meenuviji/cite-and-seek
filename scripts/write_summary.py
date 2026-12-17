"""Build results/v0.2-summary.md from the committed results/*.json files only.

Reads aggregates and IDs (L15); never reads the golden set or reports/. Uses
the latest result of each stage; generation and closed-book results are the
latest on the official generator (decision 21). The 2026-10-14 Haiku run is
shown as a labeled historical run, never compared with the official one.
Judge-based rows are labeled uncalibrated (decision 19) and shown as pending if
no judge result exists. RAG correctness rows are labeled calibrated only when the
calibration result for that judge run meets the decision 15 acceptance rule;
closed-book judge rows and RAG gain stay uncalibrated (decision 15 scope).
Closed-book has two variants (decision 22): the abstention variant is reported
as abstention discipline, and RAG gain is reported against the own-knowledge
variant.
"""

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RESULTS = REPO_ROOT / "results"
OUT = RESULTS / "v0.2-summary.md"
# Decision 21: the official v0.2 baseline generator.
OFFICIAL_GENERATOR = "openai"


def official(payload: dict) -> bool:
    return payload["config"]["generation"].get("generator") == OFFICIAL_GENERATOR


def haiku(payload: dict) -> bool:
    return payload["config"]["generation"]["model"].startswith("claude-haiku")


def latest(stage: str, predicate=lambda payload: True) -> dict | None:
    for path in sorted(RESULTS.glob(f"*-{stage}-*.json"), reverse=True):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if predicate(payload):
            return payload
    return None


def prop(m: dict) -> str:
    rate = "n/a" if m["rate"] is None else f"{m['rate']:.3f}"
    return f"{m['count']}/{m['n']} = {rate} [{m['ci95'][0]:.2f}, {m['ci95'][1]:.2f}]"


def mean(m: dict) -> str:
    return f"{m['mean']:.3f} [{m['ci95'][0]:.2f}, {m['ci95'][1]:.2f}] (n={m['n']})"


def false_abstention_hits(retrieval: dict, run: dict) -> list[str]:
    """False abstentions where retrieval had a correct file in the top 5 (IDs only)."""
    if "ids_missed_at_k" not in retrieval:
        return []
    false_abstentions = run["ids"]["false_abstention"]
    missed = set(retrieval["ids_missed_at_k"]["5"])
    hits = [i for i in false_abstentions if i not in missed]
    return [f"- False abstentions with a correct file in the top 5 (hit@5): "
            f"{len(hits)}/{len(false_abstentions)}: {', '.join(hits) or 'none'}"]


def gain_value(gain: dict) -> str:
    d = gain["difference"]
    return (f"{d['difference']:+.3f} [{d['ci95'][0]:.2f}, {d['ci95'][1]:.2f}] "
            f"(n={gain['n']}; RAG {gain['rag_correct']['count']} vs closed-book "
            f"{gain['closed_book_correct']['count']} correct)")


def gain_split(gain: dict) -> str:
    return f"{gain['only_rag_correct']} / {gain['only_closed_book_correct']} of {gain['n']}"


# Decision 15 acceptance rule, fixed before scoring: at least 12 of 15 agree, and the
# judge marked correct at most 1 answer the owner labelled incorrect.
CALIBRATION_N = 15
CALIBRATION_MIN_AGREE = 12
CALIBRATION_MAX_JUDGE_CORRECT_OWNER_INCORRECT = 1


def calibration_passes(calibration: dict | None) -> bool:
    if not calibration:
        return False
    agreement = calibration["agreement"]
    false_correct = calibration["confusion_judge_by_owner"]["correct"]["incorrect"]
    return (agreement["n"] == CALIBRATION_N and agreement["count"] >= CALIBRATION_MIN_AGREE
            and false_correct <= CALIBRATION_MAX_JUDGE_CORRECT_OWNER_INCORRECT)


def cohen_kappa(matrix: dict) -> float | None:
    """Unweighted Cohen's kappa from the judge-by-owner confusion counts. Reported, never decisive."""
    labels = list(matrix)
    n = sum(matrix[j][o] for j in labels for o in labels)
    if n == 0:
        return None
    observed = sum(matrix[label][label] for label in labels) / n
    expected = sum(sum(matrix[label].values()) * sum(matrix[j][label] for j in labels)
                   for label in labels) / n ** 2
    return None if expected == 1 else (observed - expected) / (1 - expected)


def run_ref(payload: dict | None) -> str:
    return f"`{payload['run_id']}` (git `{payload['config']['git_commit'][:7]}`)" if payload else "pending"


def historical_section(run: dict | None) -> list[str]:
    """The 2026-10-14 Haiku run: shown for the record, never compared with the official run."""
    if not run:
        return []
    m = run["metrics"]
    return [
        "## Historical run: Claude Haiku 4.5 (not the baseline)",
        "",
        f"`{run['run_id']}` (git `{run['config']['git_commit'][:7]}`), `{run['config']['generation']['model']}`, "
        "temperature 0, same retrieval and prompt. Its judge run stopped at the free-tier quota and wrote no "
        "result, and its closed-book run was rejected (`organization_on_hold`), so it has no correctness or "
        "RAG-gain numbers. Superseded by decisions 20 and 21. A different generator: not comparable with the "
        "official baseline.",
        "",
        "| Metric | Value (95% interval) |",
        "|---|---|",
        f"| Correct abstention (unanswerable) | {prop(m['correct_abstention'])} |",
        f"| False abstention (answerable) | {prop(m['false_abstention'])} |",
        f"| Format violations (of abstentions) | {prop(m['abstention_format_violation'])} |",
        f"| Citation validity | {prop(m['citation_validity'])} |",
        f"| Answers with an invalid citation | {prop(m['answers_with_invalid_citation'])} |",
        f"| Cost, {run['n_questions']} questions | ${run['usage']['cost_usd']:.4f} |",
        "",
    ]


def table_rows(retrieval, run, judge, closed, closed_judge, gain, knowledge, knowledge_judge,
               knowledge_gain, incidents, calibration) -> list[str]:
    rag_label = "calibrated judge" if calibration_passes(calibration) else "uncalibrated judge"
    rows = ["| Area | Metric | Value (95% interval) |", "|---|---|---|"]
    for k in ("1", "3", "5", "10"):
        m = retrieval["metrics"][k]
        tag = " (pipeline k)" if k == "5" else ""
        rows.append(f"| Retrieval | hit@{k}{tag} | {prop(m['hit'])} |")
        rows.append(f"| Retrieval | recall@{k}{tag} | {mean(m['recall'])} |")
        rows.append(f"| Retrieval | MRR@{k}{tag} | {mean(m['mrr'])} |")
    m = run["metrics"]
    rows += [
        f"| Abstention | Correct abstention (unanswerable) | {prop(m['correct_abstention'])} |",
        f"| Abstention | False abstention (answerable) | {prop(m['false_abstention'])} |",
        f"| Abstention | Format violations (of abstentions) | {prop(m['abstention_format_violation'])} |",
        f"| Citations | Citation validity (exact match to a retrieved chunk) | {prop(m['citation_validity'])} |",
        f"| Citations | Answers with an invalid citation | {prop(m['answers_with_invalid_citation'])} |",
        f"| Citations | Answers with no citation | {prop(m['answers_without_citations'])} |",
    ]
    if judge:
        jm = judge["metrics"]
        rows += [
            f"| Correctness ({rag_label}) | Correct, of all answerable | {prop(jm['correct_over_answerable'])} |",
            f"| Correctness ({rag_label}) | Correct or partial, of all answerable | {prop(jm['correct_or_partial_over_answerable'])} |",
        ]
        for label in ("correct", "partial", "incorrect"):
            rows.append(f"| Correctness ({rag_label}) | {label.capitalize()}, of judged answers | "
                        f"{prop(jm['label_share_of_judged'][label])} |")
        if calibration:
            matrix = calibration["confusion_judge_by_owner"]
            kappa = cohen_kappa(matrix)
            rows.append(
                f"| Judge calibration (decision 15) | Agreement with owner labels, RAG answers | "
                f"{prop(calibration['agreement'])}; judge correct where owner incorrect: "
                f"{matrix['correct']['incorrect']}; Cohen's kappa "
                f"{'n/a' if kappa is None else f'{kappa:.2f}'} (reported, not decisive); rule "
                f"{'met' if calibration_passes(calibration) else 'not met'} |")
    else:
        rows.append("| Correctness (uncalibrated judge) | Correct, of all answerable | "
                    "pending: judge free-tier quota (decision 19) |")
    # Decision 22: the abstention variant measures refusal without evidence, not knowledge.
    area = "Closed-book, abstention instruction"
    if closed:
        cm = closed["metrics"]
        rows += [
            f"| {area} | Refused without evidence, answerable | {prop(cm['false_abstention'])} |",
            f"| {area} | Refused without evidence, unanswerable | {prop(cm['correct_abstention'])} |",
        ]
        if closed_judge and gain:
            rows += [
                f"| {area} (uncalibrated judge) | Correct, of all answerable | "
                f"{prop(closed_judge['metrics']['correct_over_answerable'])} |",
                f"| {area} (uncalibrated judge) | RAG gain over this variant (a comparison against abstention) | "
                f"{gain_value(gain)} |",
                f"| {area} (uncalibrated judge) | Correct with RAG only / this variant only | {gain_split(gain)} |",
            ]
    else:
        rows.append(f"| {area} | Abstention discipline | pending |")
    area = "Closed-book, own knowledge"
    if knowledge and knowledge_judge and knowledge_gain:
        km, kj = knowledge["metrics"], knowledge_judge["metrics"]
        unanswerable = km["correct_abstention"]
        rows += [
            f"| {area} (uncalibrated judge) | Correct, of all answerable | {prop(kj['correct_over_answerable'])} |",
            f"| {area} (uncalibrated judge) | Correct or partial, of all answerable | "
            f"{prop(kj['correct_or_partial_over_answerable'])} |",
            f"| {area} | Answered unanswerable questions (no abstention rule) | "
            f"{unanswerable['n'] - unanswerable['count']}/{unanswerable['n']} |",
            f"| {area} (uncalibrated judge) | **RAG gain** (paired difference in correct rate) | "
            f"{gain_value(knowledge_gain)} |",
            f"| {area} (uncalibrated judge) | Correct with RAG only / closed-book only | "
            f"{gain_split(knowledge_gain)} |",
        ]
    else:
        rows.append(f"| {area} | Correctness and RAG gain | pending (decision 22) |")
    u, lat = run["usage"], run["latency_s"]
    rows += [
        f"| Cost | Generation, {run['n_questions']} questions | ${u['cost_usd']:.4f} "
        f"({u['input_tokens']} input / {u['output_tokens']} output tokens); "
        f"${u['cost_usd'] / run['n_questions']:.5f} per question |",
        f"| Latency | Generation call per question | mean {lat['mean']:.2f}s, median {lat['median']:.2f}s, "
        f"p90 {lat['p90']:.2f}s |",
    ]
    for label, payload in (("Closed-book, abstention instruction", closed),
                           ("Closed-book, own knowledge", knowledge)):
        if payload:
            cu, clat = payload["usage"], payload["latency_s"]
            rows += [
                f"| Cost | {label}, {payload['n_questions']} questions | ${cu['cost_usd']:.4f} "
                f"({cu['input_tokens']} input / {cu['output_tokens']} output tokens) |",
                f"| Latency | {label}, per question | mean {clat['mean']:.2f}s, "
                f"median {clat['median']:.2f}s, p90 {clat['p90']:.2f}s |",
            ]
    for k in ("1", "5", "10"):
        im = incidents["metrics"][k]
        rows.append(f"| Incidents (separate set) | hit@{k}, leave-one-out by file | {prop(im['hit'])} |")
    rows.append(f"| Incidents (separate set) | recall@5 | {mean(incidents['metrics']['5']['recall'])} |")
    return rows


def main() -> None:
    retrieval = latest("retrieval")
    run = latest("run", official)
    historical = latest("run", haiku)
    incidents = latest("incidents")
    dev = latest("devoverlap")
    judge = latest("judge", lambda p: p["source_run_id"] == run["run_id"])
    closed = latest("closedbook", official)
    closed_judge = closed and latest("judge", lambda p: p["source_run_id"] == closed["run_id"])
    knowledge = latest("knowledge", official)
    knowledge_judge = knowledge and latest("judge", lambda p: p["source_run_id"] == knowledge["run_id"])
    calibration = judge and latest("calibration", lambda p: p["judge_run_id"] == judge["run_id"])
    gain = knowledge_gain = None
    if judge and (closed_judge or knowledge_judge):
        import sys
        sys.path.insert(0, str(REPO_ROOT / "src"))
        from cite_and_seek.eval.judge_stage import rag_gain
        gain = closed_judge and rag_gain(judge, closed_judge)
        knowledge_gain = knowledge_judge and rag_gain(judge, knowledge_judge)

    config = run["config"]
    generation = config["generation"]
    price = config["price_per_mtok_usd"]
    if judge:
        judge_run = f"`{judge['run_id']}` (git `{judge['config']['git_commit'][:7]}`)"
        judge_model = f"`{judge['config']['judge']['model']}`, temperature 0, JSON schema"
        judge_prompt = f"`{judge['config']['judge']['system_prompt_sha256']}`"
    else:
        judge_run = judge_model = judge_prompt = "pending"
    lines = [
        "# v0.2 baseline results",
        "",
        "Generated by `scripts/write_summary.py` from `results/*.json` (aggregates and IDs only). "
        f"Tuning split: {run['n_questions']} questions "
        f"({run['metrics']['false_abstention']['n']} answerable, {run['metrics']['correct_abstention']['n']} unanswerable). "
        "Proportions: count/n = rate [95% Wilson]. Recall and MRR: mean [95% percentile bootstrap, "
        "seed 2026, 10,000 resamples]. RAG gain: paired difference in correct rate [95% Newcombe hybrid "
        "score interval]. "
        + ("RAG correctness rows are **calibrated**: the judge met the decision 15 acceptance rule against "
           "the owner's labels. Closed-book judge rows and RAG gain stay **uncalibrated**, because the "
           "calibration sample held only RAG answers (decision 15)."
           if calibration_passes(calibration) else
           "Judge-based numbers are **uncalibrated** (decision 19)."),
        "",
        "Closed-book has two variants (decision 22), both on the official generator with no retrieved chunks. "
        "The **abstention instruction** variant tells the model to abstain unless it knows the answer; it is "
        "reported as abstention discipline. The **own knowledge** variant names the repository and has no "
        "abstention or citation rule; RAG gain is reported against it.",
        "",
        f"Official v0.2 baseline generator: `{generation['model']}` (decision 21). The historical Haiku run "
        "is listed separately below and is not comparable.",
        "",
        *table_rows(retrieval, run, judge, closed, closed_judge, gain, knowledge, knowledge_judge,
                    knowledge_gain, incidents, calibration),
        "",
        "## Question IDs behind the error rates",
        "",
        f"- Retrieval misses at k = 10: {', '.join(retrieval['ids_missed_at_10']) or 'none'}",
        f"- False abstentions: {', '.join(run['ids']['false_abstention']) or 'none'}",
        *false_abstention_hits(retrieval, run),
        f"- Missed abstentions: {', '.join(run['ids']['missed_abstention']) or 'none'}",
        f"- Answers with an invalid citation: {', '.join(run['ids']['invalid_citation']) or 'none'}",
        f"- Answers with no citation: {', '.join(run['ids']['without_citations']) or 'none'}",
    ]
    if judge:
        lines.append(f"- Judged incorrect ({'calibrated' if calibration_passes(calibration) else 'uncalibrated'}): "
                     f"{', '.join(judge['ids_by_outcome']['incorrect']) or 'none'}")
        if judge["ids_by_outcome"]["judge_error"]:
            lines.append(f"- Judge errors: {', '.join(judge['ids_by_outcome']['judge_error'])}")
    if knowledge_judge:
        lines.append(f"- Closed-book own knowledge, judged correct (uncalibrated): "
                     f"{', '.join(knowledge_judge['ids_by_outcome']['correct']) or 'none'}")
    lines.append(f"- Incident retrieval misses at k = 10: {', '.join(incidents['ids_missed_at_10']) or 'none'}")
    by_type = run["metrics"]["abstention_format_violation"]["by_type"]
    lines += [
        f"- Abstention-format violations by type: "
        + (", ".join(f"{name} {count}" for name, count in sorted(by_type.items())) or "none")
        + " (embedded_marker counts non-abstaining answers that contain the marker; "
        "the other types are among abstentions, and one abstention can have several)",
        "",
        *historical_section(historical),
        "## Dev-query overlap (L12)",
        "",
        "Highest cosine similarity of each owner-written dev query to any tuning-split golden question "
        "(all-MiniLM-L6-v2). Dev queries were used only for smoke tests, never for tuning.",
        "",
        "| Dev query | Max cosine |",
        "|---|---|",
        *[f"| {row['dev_query']} | {row['max_cosine']:.4f} |" for row in dev["max_similarity"]],
        "",
        "## Run configuration",
        "",
        "| Item | Value |",
        "|---|---|",
        f"| Retrieval run | `{retrieval['run_id']}` (git `{retrieval['config']['git_commit'][:7]}`) |",
        f"| Generation run | `{run['run_id']}` (git `{config['git_commit'][:7]}`) |",
        f"| Judge run | {judge_run} |",
        f"| Closed-book run, abstention instruction | {run_ref(closed)} |",
        f"| Closed-book judge run, abstention instruction | {run_ref(closed_judge)} |",
        f"| Closed-book run, own knowledge | {run_ref(knowledge)} |",
        f"| Closed-book judge run, own knowledge | {run_ref(knowledge_judge)} |",
        f"| Judge calibration run | {run_ref(calibration)} |",
        f"| Incident run | `{incidents['run_id']}` (git `{incidents['config']['git_commit'][:7]}`) |",
        f"| Clean tree enforced | {all(p['config'].get('clean_tree_enforced') and not p['config']['git_dirty'] for p in filter(None, (retrieval, run, judge, closed, closed_judge, knowledge, knowledge_judge, incidents, dev)))} |",
        f"| Embedding model | `{config['embedding_model']}` |",
        f"| Chunk size | {config['chunk_tokens']} tokens, no overlap |",
        f"| Retriever | {config['retriever']}, k = {config['pipeline_k']} |",
        f"| Generation model | `{generation['model']}` via the {generation['api'].capitalize()} API, "
        f"temperature {generation['temperature']}, reasoning effort `{generation['reasoning_effort']}`, "
        f"max output {generation['max_output_tokens']} tokens, truncation {generation['truncation']} |",
        f"| Model ID reported by responses | {', '.join(f'`{m}`' for m in generation['response_models'])} |",
        f"| Pre-flight | largest prompt {generation['preflight']['max_prompt_tokens']} tokens, headroom "
        f"{generation['preflight']['headroom_tokens']} of {generation['context_window']}; cost upper bound "
        f"${generation['preflight']['estimated_cost_usd_upper_bound']:.2f} (limit ${generation['preflight']['cost_limit_usd']:.2f}) |",
        f"| Generation prompt SHA-256 | `{generation['system_prompt_sha256']}` |",
        *[f"| Closed-book prompt SHA-256, {label} | `{payload['config']['closed_book_system_prompt_sha256']}` |"
          for label, payload in (("abstention instruction", closed), ("own knowledge", knowledge)) if payload],
        f"| Judge model | {judge_model} |",
        f"| Judge prompt SHA-256 | {judge_prompt} |",
        f"| Split | seed {config['split']['seed']}, split file SHA-256 `{config['split']['file_sha256'][:16]}…`, "
        f"golden SHA-256 `{config['split']['golden_sha256'][:16]}…` |",
        f"| Price basis | ${price['input']:.2f} input, ${price['cached_input']:.3f} cached input, "
        f"${price['output']:.2f} output, per million tokens (published, 2026-12-10) |",
        "",
        "## Known gaps",
        "",
        f"- **Small sample.** {run['metrics']['correct_abstention']['n']} unanswerable questions in the tuning split: "
        "one abstention moves the abstention rate by about 17 points. Read the intervals, not the point estimates.",
        "- **Public golden set.** Future models may train on it; the own-knowledge closed-book variant "
        "(decision 22) is the guard. "
        + (f"It was judged correct on {knowledge_judge['metrics']['correct_over_answerable']['count']}"
           f"/{knowledge_judge['metrics']['correct_over_answerable']['n']} answerable questions with no retrieval. "
           "The judge cannot tell whether a correct closed-book answer comes from knowing this repository, "
           "from the public golden set, or from conventions common to similar APIs; a rise in this count "
           "on a later model is the signal to watch."
           if knowledge_judge else "It is still pending."),
        "- **The abstention variant is not a knowledge baseline** (decision 22). "
        + (f"It refused on {closed['metrics']['false_abstention']['count']}/{closed['metrics']['false_abstention']['n']} "
           "answerable questions, so RAG gain over it is a comparison against abstention. It is reported as "
           "abstention discipline only." if closed else ""),
        "- **The own-knowledge variant has no abstention rule**, so its answers to unanswerable questions are "
        "not scored; the judge grades answerable questions only.",
        "- **No faithfulness metric** (decision 18). The judge measures agreement with the reference answer; "
        "citation validity checks only that each citation points at a retrieved chunk.",
        ("- **Judge calibration is narrow** (decision 15). The judge agreed with the owner on "
         f"{calibration['agreement']['count']}/{calibration['agreement']['n']} RAG answers (Wilson lower bound "
         f"{calibration['agreement']['ci95'][0]:.2f}). The second condition was tested on only "
         f"{sum(calibration['confusion_judge_by_owner'][j]['incorrect'] for j in calibration['confusion_judge_by_owner'])} "
         "answers the owner labelled incorrect, and the labels come from one grading pass by one grader. "
         "The sample held only RAG answers and one partial, so closed-book judge rows and RAG gain stay "
         "uncalibrated."
         if calibration_passes(calibration) else
         "- **Uncalibrated judge** (decision 19). The judge has not met the decision 15 acceptance rule."),
        "- **Hosted generation is not bit-reproducible** (decision 21). Temperature 0 with reasoning effort "
        "`none`; the Responses API has no seed, so a rerun may differ slightly.",
        "- **Incident answers not scored** (decision 19): incident results are retrieval only.",
        "- **SCN-07 hint** (decision 11). Its situation text hints at its cause, so its retrieval score is likely optimistic.",
        "- **Format heuristic.** The `multi_sentence` abstention check counts sentence-ending punctuation and can "
        "over-count abbreviations.",
        "- **Dev-query overlap.** One dev query has a max cosine of "
        f"{max(r['max_cosine'] for r in dev['max_similarity']):.2f} to a tuning question. Dev queries were not "
        "used for any tuning, so this is recorded, not corrected.",
        "",
    ]
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
