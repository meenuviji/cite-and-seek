"""`cite-and-seek eval run`: generate answers for the split with the v0.1 pipeline.

Answers are saved to reports/runs/<run_id>/answers.jsonl, where the judge
(Commit F) and calibration read them; they are never regenerated. results/
gets aggregates and IDs only (L7, L15).
"""

import json
import os
import statistics
import sys
import time

from dotenv import load_dotenv

from cite_and_seek.cli import DEFAULT_K, build_retriever
from cite_and_seek.eval import REPO_ROOT
from cite_and_seek.eval.answer_checks import abstention_violations, check_citations
from cite_and_seek.eval.golden import load_golden
from cite_and_seek.eval.runinfo import (REPORTS_DIR, new_run_id, require_clean_tree,
                                        run_config, sha256_text, write_results)
from cite_and_seek.eval.stats import proportion
from cite_and_seek.generation import (CLOSED_BOOK_KNOWLEDGE_SYSTEM_PROMPT, CLOSED_BOOK_SYSTEM_PROMPT,
                                      COST_LIMIT_USD, DEFAULT_GENERATOR, DEFAULT_PROMPT,
                                      OLLAMA_NUM_CTX, OLLAMA_NUM_PREDICT, OLLAMA_PROBE_NUM_CTX,
                                      OPENAI_CONTEXT_WINDOW, OPENAI_MAX_OUTPUT_TOKENS,
                                      PRICE_PER_MTOK, ContextOverflowError, CostLimitError,
                                      GenerationError, GeneratorSetupError, OllamaGenerator,
                                      OpenAIGenerator, cost_usd, estimate_cost_usd,
                                      generation_config, make_generator)


def require_env_key(name: str) -> None:
    """Fail before any work if an API key is missing; never prints the value."""
    load_dotenv(REPO_ROOT / ".env")
    if not os.environ.get(name):
        sys.exit(f"{name} is not set (expected in .env at the repository root)")


def run_stage_name(closed_book: bool, knowledge: bool, prompt_name: str = DEFAULT_PROMPT,
                   noise_control: bool = False) -> str:
    """Each variant has its own stage, so `latest` never mixes them (decisions 22, 24).

    Only official v0.2-prompt RAG runs are stage "run"; the v0.3 prompt variant and the
    noise-control rerun never become the latest "run" that the v0.2 summary reads.
    """
    if knowledge:
        return "knowledge"
    if closed_book:
        return "closedbook"
    if prompt_name == "v03-relaxed":
        return "relaxed"
    return "noise" if noise_control else "run"


def run_generation(final: bool, closed_book: bool = False,
                   generator_name: str = DEFAULT_GENERATOR, knowledge: bool = False,
                   prompt_name: str = DEFAULT_PROMPT, noise_control: bool = False) -> None:
    if closed_book and knowledge:
        sys.exit("choose one closed-book variant: --closed-book or --closed-book-knowledge")
    if noise_control and (prompt_name != DEFAULT_PROMPT or closed_book or knowledge):
        sys.exit("--noise-control reruns the v02 RAG prompt only: no --prompt, no closed-book")
    stage = run_stage_name(closed_book, knowledge, prompt_name, noise_control)
    closed_book = closed_book or knowledge  # both variants retrieve nothing
    require_clean_tree()
    if generator_name == "haiku":
        require_env_key("ANTHROPIC_API_KEY")
    if generator_name == "openai":
        require_env_key("OPENAI_API_KEY")
    try:
        # Built first: a missing or changed local model stops the run before any work.
        generator = make_generator(generator_name, closed_book, knowledge, prompt_name)
    except (GeneratorSetupError, ValueError) as error:
        sys.exit(str(error))
    generation = generation_config(generator_name, prompt_name)
    price = PRICE_PER_MTOK[generator_name]
    questions, all_hits = retrieve_all(final, closed_book)
    if isinstance(generator, OllamaGenerator):
        generation["ollama_server_version"] = generator.server_version
        try:
            # Every prompt is counted before any answer: one that would not fit stops the run here.
            max_prompt = generator.preflight(
                [generator.prompt(q.question, hits) for q, hits in zip(questions, all_hits)])
        except ContextOverflowError as error:
            sys.exit(f"refusing to run: {error}")
        generation["preflight"] = preflight_record(max_prompt)
        generator.warm_up()  # model load; outside every timing and every result row
        generation["warm_up"] = {"done": True, "excluded_from_results": True}
    if isinstance(generator, OpenAIGenerator):
        try:
            # Every prompt is counted before any answer: too long or too costly stops the run here.
            counts = generator.preflight(
                [generator.prompt(q.question, hits) for q, hits in zip(questions, all_hits)])
        except (ContextOverflowError, CostLimitError) as error:
            sys.exit(f"refusing to run: {error}")
        generation["preflight"] = openai_preflight_record(counts)
    run_id = new_run_id(stage)
    detail_dir = REPORTS_DIR / run_id
    detail_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    with (detail_dir / "answers.jsonl").open("w", encoding="utf-8") as handle:
        for q, hits in zip(questions, all_hits):
            start = time.perf_counter()
            try:
                answer = generator.generate(q.question, hits)
                error = None
            except GenerationError as exc:
                answer, error = None, str(exc)
            except ContextOverflowError as exc:
                sys.exit(f"run {run_id} stopped at {q.id}, no results written: {exc}")
            latency = time.perf_counter() - start
            retrieved = [(h.chunk.source_path, h.chunk.start_line, h.chunk.end_line) for h in hits]
            row = {
                "id": q.id,
                "answerable": q.answerable,
                "retrieved": retrieved,
                "latency_s": latency,
                "error": error,
            }
            if answer:
                row.update(text=answer.text, abstained=answer.abstained, model=answer.model,
                           input_tokens=answer.input_tokens, output_tokens=answer.output_tokens,
                           cached_input_tokens=answer.cached_input_tokens,
                           reasoning_tokens=answer.reasoning_tokens,
                           cost_usd=cost_usd(answer.input_tokens, answer.output_tokens,
                                            answer.cached_input_tokens, price),
                           request_id=answer.request_id)
            rows.append(row)
            handle.write(json.dumps(row) + "\n")

    # The model ID each response reported, so a vendor-side change is visible in results/.
    generation["response_models"] = sorted({r["model"] for r in rows if not r["error"]})
    if knowledge:
        extra = {"closed_book": True, "closed_book_variant": "knowledge", "k": 0,
                 "closed_book_system_prompt_sha256": sha256_text(CLOSED_BOOK_KNOWLEDGE_SYSTEM_PROMPT)}
    elif closed_book:
        extra = {"closed_book": True, "closed_book_variant": "abstain", "k": 0,
                 "closed_book_system_prompt_sha256": sha256_text(CLOSED_BOOK_SYSTEM_PROMPT)}
    else:
        extra = {"closed_book": False, "k": DEFAULT_K}
        if noise_control:
            extra["purpose"] = "noise_control"  # decision 24: rule-based flips only, not judged
    payload = {"run_id": run_id, "stage": stage,
               "split": "held_out" if final else "tuning",
               "config": run_config(generation=generation, price_per_mtok_usd=price, **extra),
               **summarize(rows, price)}
    path = write_results(run_id, payload)
    print_summary(payload)
    print(f"wrote {path}; answers in reports/runs/{run_id}/answers.jsonl")


def retrieve_all(final: bool, closed_book: bool) -> tuple[list, list]:
    """Questions of the split and their hits. Closed-book (L13) retrieves nothing."""
    questions = load_golden(final=final)
    if closed_book:
        return questions, [[] for _ in questions]
    retriever = build_retriever()
    return questions, [retriever.search(q.question, DEFAULT_K) for q in questions]


def preflight_record(max_prompt: int) -> dict:
    """What this run's pre-flight measured. It checks against num_ctx and never changes it."""
    return {"max_prompt_tokens": max_prompt,
            "headroom_tokens": OLLAMA_NUM_CTX - max_prompt - OLLAMA_NUM_PREDICT,
            "counted_with_num_ctx": OLLAMA_PROBE_NUM_CTX,
            "check": "max_prompt_tokens + num_predict <= num_ctx, before any answer"}


def openai_preflight_record(counts: list[int]) -> dict:
    """What this run's OpenAI pre-flight measured: context fit and the cost bound it was allowed under."""
    return {"max_prompt_tokens": max(counts),
            "headroom_tokens": OPENAI_CONTEXT_WINDOW - max(counts) - OPENAI_MAX_OUTPUT_TOKENS,
            "counted_with": "responses.input_tokens.count",
            "check": "max_prompt_tokens + max_output_tokens <= context_window, before any answer",
            "estimated_cost_usd_upper_bound": round(estimate_cost_usd(counts), 6),
            "cost_limit_usd": COST_LIMIT_USD}


def summarize(rows: list[dict], price: dict) -> dict:
    done = [r for r in rows if not r["error"]]
    answerable = [r for r in done if r["answerable"]]
    unanswerable = [r for r in done if not r["answerable"]]

    violation_counts: dict[str, int] = {}
    violating_ids = []
    citations_total = citations_valid = 0
    uncited_ids, invalid_citation_ids = [], []
    for r in done:
        problems = abstention_violations(r["text"])
        for problem in problems:
            violation_counts[problem] = violation_counts.get(problem, 0) + 1
        if problems:
            violating_ids.append(r["id"])
        if not r["abstained"]:
            check = check_citations(r["text"], {tuple(c) for c in r["retrieved"]})
            citations_total += check.total
            citations_valid += check.valid
            if check.total == 0:
                uncited_ids.append(r["id"])
            if check.invalid:
                invalid_citation_ids.append(r["id"])

    abstentions = [r for r in done if r["abstained"]]
    answered = [r for r in done if not r["abstained"]]
    tokens_in = sum(r["input_tokens"] for r in done)
    tokens_out = sum(r["output_tokens"] for r in done)
    latencies = sorted(r["latency_s"] for r in done)
    return {
        "n_questions": len(rows),
        "errors": {"count": len(rows) - len(done),
                   "ids": sorted(r["id"] for r in rows if r["error"])},
        "metrics": {
            "correct_abstention": proportion(sum(r["abstained"] for r in unanswerable), len(unanswerable)),
            "false_abstention": proportion(sum(r["abstained"] for r in answerable), len(answerable)),
            "abstention_format_violation": {
                **proportion(sum(bool(abstention_violations(r["text"])) for r in abstentions),
                             len(abstentions)),
                "by_type": violation_counts,
            },
            "citation_validity": proportion(citations_valid, citations_total),
            "answers_without_citations": proportion(len(uncited_ids), len(answered)),
            "answers_with_invalid_citation": proportion(len(invalid_citation_ids), len(answered)),
        },
        "ids": {
            "false_abstention": sorted(r["id"] for r in answerable if r["abstained"]),
            "missed_abstention": sorted(r["id"] for r in unanswerable if not r["abstained"]),
            "format_violation": sorted(violating_ids),
            "without_citations": sorted(uncited_ids),
            "invalid_citation": sorted(invalid_citation_ids),
        },
        "usage": {
            "input_tokens": tokens_in,
            "output_tokens": tokens_out,
            "cached_input_tokens": sum(r.get("cached_input_tokens", 0) for r in done),
            "reasoning_tokens": sum(r.get("reasoning_tokens", 0) for r in done),
            # Per-question cost_usd is in reports/runs/<run_id>/answers.jsonl.
            "cost_usd": round(sum(cost_usd(r["input_tokens"], r["output_tokens"],
                                         r.get("cached_input_tokens", 0), price) for r in done), 6),
        },
        # Per-question latency is in reports/runs/<run_id>/answers.jsonl (latency_s).
        "latency_s": {
            "mean": statistics.mean(latencies) if latencies else None,
            "median": statistics.median(latencies) if latencies else None,
            "p90": latencies[int(0.9 * (len(latencies) - 1))] if latencies else None,
            "scope": "generation call only, per question",
        },
    }


def fmt(metric: dict) -> str:
    rate = "n/a" if metric["rate"] is None else f"{metric['rate']:.3f}"
    return f"{metric['count']}/{metric['n']} = {rate} [{metric['ci95'][0]:.2f}, {metric['ci95'][1]:.2f}]"


def print_summary(payload: dict) -> None:
    m, ids = payload["metrics"], payload["ids"]
    print(f"run {payload['run_id']}: {payload['n_questions']} questions ({payload['split']}), "
          f"{payload['errors']['count']} errors {payload['errors']['ids']}")
    print(f"correct abstention (unanswerable): {fmt(m['correct_abstention'])}  missed: {ids['missed_abstention']}")
    print(f"false abstention (answerable):     {fmt(m['false_abstention'])}  ids: {ids['false_abstention']}")
    print(f"abstention format violations:      {fmt(m['abstention_format_violation'])}  "
          f"by type: {m['abstention_format_violation']['by_type']}")
    print(f"citation validity (citations):     {fmt(m['citation_validity'])}")
    print(f"answers with an invalid citation:  {fmt(m['answers_with_invalid_citation'])}  ids: {ids['invalid_citation']}")
    print(f"answers with no citation:          {fmt(m['answers_without_citations'])}  ids: {ids['without_citations']}")
    u, lat = payload["usage"], payload["latency_s"]
    print(f"tokens: in {u['input_tokens']} / out {u['output_tokens']}; cost ${u['cost_usd']:.4f}")
    print(f"latency (generation): mean {lat['mean']:.2f}s, median {lat['median']:.2f}s, p90 {lat['p90']:.2f}s")
