"""Command-line interface: search (retrieval only), ask (retrieval plus generation), eval, and agent."""

import argparse
import sys
import time
from pathlib import Path

import anthropic
import httpx
import openai
from dotenv import load_dotenv

from cite_and_seek.corpus import load_corpus, load_tokenizer
from cite_and_seek.embedding import MiniLMEmbedder
from cite_and_seek.generation import (DEFAULT_GENERATOR, DEFAULT_PROMPT, GENERATORS,
                                      PRICE_PER_MTOK, PROMPTS,
                                      ContextOverflowError, CostLimitError, GenerationError,
                                      GeneratorSetupError, OllamaGenerator, OpenAIGenerator,
                                      cost_usd, make_generator)
from cite_and_seek.retrieval import DenseRetriever, Hit, NumpyIndex

REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS_ROOT = REPO_ROOT / "corpus"
# Chosen by convention, not tuned.
DEFAULT_K = 5


def build_retriever(corpus_root: Path = CORPUS_ROOT) -> DenseRetriever:
    chunks = load_corpus(corpus_root, load_tokenizer())
    embedder = MiniLMEmbedder()
    return DenseRetriever(embedder, NumpyIndex(embedder.dim), chunks)


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("k must be at least 1")
    return number


def citation(hit: Hit) -> str:
    return f"{hit.chunk.source_path}:{hit.chunk.start_line}-{hit.chunk.end_line}"


def search(question: str, k: int) -> None:
    for rank, hit in enumerate(build_retriever().search(question, k), start=1):
        print(f"[{rank}] {hit.score:.4f}  {citation(hit)}")
        for line in hit.chunk.text.rstrip("\n").splitlines():
            print(f"    {line}")
        print()


def ask(question: str, k: int, generator_name: str = DEFAULT_GENERATOR,
        prompt_name: str = DEFAULT_PROMPT) -> None:
    # The API key is loaded into the environment at runtime only; it is never printed.
    load_dotenv(REPO_ROOT / ".env")
    try:
        generator = make_generator(generator_name, prompt_name=prompt_name)
    except (GeneratorSetupError, ValueError) as error:
        sys.exit(str(error))
    hits = build_retriever().search(question, k)
    if isinstance(generator, OllamaGenerator):
        try:
            generator.preflight([generator.prompt(question, hits)])
        except ContextOverflowError as error:
            sys.exit(f"refusing to answer: {error}")
        generator.warm_up()  # model load, kept out of the latency below
    if isinstance(generator, OpenAIGenerator):
        try:
            generator.preflight([generator.prompt(question, hits)])
        except (ContextOverflowError, CostLimitError) as error:
            sys.exit(f"refusing to answer: {error}")
        except openai.APIError as error:
            sys.exit(f"OpenAI error during pre-flight: {type(error).__name__}")
    start = time.perf_counter()
    try:
        answer = generator.generate(question, hits)
    except (GenerationError, ContextOverflowError) as error:
        sys.exit(f"generation stopped early: {error}")
    except httpx.HTTPError as error:
        sys.exit(f"Ollama error: {type(error).__name__}: {error}")
    except anthropic.APIStatusError as error:
        request_id = error.response.headers.get("request-id")
        sys.exit(f"API error: {type(error).__name__} (status {error.status_code}, request {request_id})")
    except anthropic.APIConnectionError as error:
        sys.exit(f"API connection error: {type(error).__name__}")
    except anthropic.AnthropicError as error:
        sys.exit(f"API client error: {type(error).__name__}")
    except openai.APIStatusError as error:
        sys.exit(f"OpenAI error: {type(error).__name__} (status {error.status_code}, "
                 f"request {error.request_id})")
    except openai.OpenAIError as error:
        sys.exit(f"OpenAI client error: {type(error).__name__}")
    latency = time.perf_counter() - start

    print(answer.text)
    print("\nRetrieved:")
    for rank, hit in enumerate(hits, start=1):
        print(f"  [{rank}] {hit.score:.4f}  {citation(hit)}")
    cost = cost_usd(answer.input_tokens, answer.output_tokens, answer.cached_input_tokens,
                    PRICE_PER_MTOK[generator_name])
    print(f"\n{answer.model} | abstained={answer.abstained} | in {answer.input_tokens} "
          f"/ out {answer.output_tokens} tokens | ${cost:.6f} | {latency:.2f}s"
          + (f" | request {answer.request_id}" if answer.request_id else ""))


def add_generator_argument(command: argparse.ArgumentParser) -> None:
    command.add_argument("--generator", choices=GENERATORS, default=DEFAULT_GENERATOR,
                         help=f"generation model (default {DEFAULT_GENERATOR}; decision 21)")


def add_prompt_argument(command: argparse.ArgumentParser, help_text: str) -> None:
    command.add_argument("--prompt", dest="prompt_name", choices=tuple(PROMPTS),
                         default=DEFAULT_PROMPT, help=help_text)


def main() -> None:
    parser = argparse.ArgumentParser(prog="cite-and-seek")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("search", "print the top-k chunks for a question"),
        ("ask", "answer a question from the top-k chunks, with citations"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("question")
        command.add_argument("-k", type=positive_int, default=DEFAULT_K,
                             help=f"number of chunks to retrieve (default {DEFAULT_K})")
        if name == "ask":
            add_generator_argument(command)
            add_prompt_argument(command, f"generation prompt (default {DEFAULT_PROMPT}); "
                                         "smoke-test variants on dev-set queries only (decision 7)")
    eval_parser = commands.add_parser("eval", help="evaluation harness (aggregates and IDs only)")
    eval_commands = eval_parser.add_subparsers(dest="eval_command", required=True)
    split_commands = {}
    for name, help_text in (
        ("check", "load golden set and incidents, normalize paths, report counts"),
        ("retrieval", "file-level hit@k, recall@k, MRR on the golden split"),
        ("run", "generate answers for the golden split; abstention and citation checks"),
        ("judge", "grade a saved run's answers with the LLM judge (uncalibrated in v0.2)"),
    ):
        split_commands[name] = eval_commands.add_parser(name, help=help_text)
        split_commands[name].add_argument("--final", action="store_true",
                                          help="use the held-out split (once, at v1.0)")
    add_generator_argument(split_commands["run"])
    add_prompt_argument(split_commands["run"], f"generation prompt (default {DEFAULT_PROMPT}); "
                                               "v03-relaxed is the decision 24 variant, stage 'relaxed'")
    split_commands["run"].add_argument("--system", choices=("rag", "agent"), default="rag",
                                       help="rag (default) or agent: the v2.0 agent (decision 26; "
                                            "stage 'agent'; tuning split until the freeze)")
    split_commands["run"].add_argument("--noise-control", action="store_true",
                                       help="rerun the v02 prompt as decision 24's noise control "
                                            "(stage 'noise'; not judged)")
    split_commands["run"].add_argument("--regenerate-errors", metavar="RUN_ID",
                                       help="regenerate only this run's errored question IDs with its "
                                            "recorded configuration (decision 24 amendment); no other flags")
    split_commands["run"].add_argument("--closed-book", action="store_true",
                                       help="closed-book, abstention variant: no chunks (L13)")
    split_commands["run"].add_argument("--closed-book-knowledge", action="store_true",
                                       help="closed-book, own-knowledge variant: no chunks, "
                                            "no abstention rule (decision 22)")
    split_commands["judge"].add_argument("--run", dest="source_run",
                                         help="run_id to judge (default: latest run)")
    split_commands["judge"].add_argument("--closed-book", action="store_true",
                                         help="default to the latest closed-book run")
    split_commands["judge"].add_argument("--closed-book-knowledge", action="store_true",
                                         help="default to the latest closed-book knowledge run")
    split_commands["judge"].add_argument("--resume", metavar="JUDGE_RUN_ID",
                                         help="continue an interrupted judge run with the same judge")
    eval_commands.add_parser("incidents", help="incident retrieval with leave-one-out by file")
    eval_commands.add_parser("dev-overlap", help="dev-query similarity to golden questions (L12)")
    calibrate = eval_commands.add_parser("calibrate", help="blind owner grading for judge calibration")
    calibrate_commands = calibrate.add_subparsers(dest="calibrate_command", required=True)
    grade = calibrate_commands.add_parser(
        "grade", help="owner labels generated answers one at a time (prints golden content)")
    grade.add_argument("--run", dest="source_run", help="generation run_id (default: latest run)")
    score = calibrate_commands.add_parser("score", help="judge-owner agreement on owner-labeled IDs")
    score.add_argument("--judge-run", required=True, help="finished judge run_id")
    owner_grade = eval_commands.add_parser(
        "owner-grade", help="owner labels flipped answers blind to the judge (decision 24; "
                            "prints golden content)")
    owner_grade.add_argument("--run", dest="variant_run", required=True, help="variant run_id")
    owner_grade.add_argument("--baseline", dest="baseline_run", required=True,
                             help="baseline run_id (the official v0.2 run)")
    agent_grade = eval_commands.add_parser(
        "agent-grade", help="decision 26 owner check on an agent tuning run, blind to the judge "
                            "(prints golden content)")
    agent_grade.add_argument("--run", dest="agent_run", required=True, help="agent tuning run_id")
    prose = eval_commands.add_parser(
        "prose-review", help="owner's blind prose-refusal review of both arms' held-out answers "
                             "(decision 26; prints golden questions)")
    prose.add_argument("--rag", dest="rag_run", required=True, help="frozen RAG v1.0 held-out run_id")
    prose.add_argument("--agent", dest="agent_run", required=True, help="agent held-out run_id")
    compare = eval_commands.add_parser(
        "compare-agent", help="apply decision 26 to an agent run against frozen RAG v1.0 (counts and IDs only)")
    for flag, help_text in (("--baseline", "frozen v1.0 RAG run_id, same split"), ("--baseline-judge", "its judge run_id"),
                            ("--variant", "agent run_id"), ("--variant-judge", "its judge run_id")):
        compare.add_argument(flag, required=True, help=help_text)
    compare.add_argument("--tuning-agent", help="held-out mode only: the final tuning agent run, for sub-claims")
    d24 = eval_commands.add_parser("decision24", help="apply decision 24's keep rule (counts and IDs only)")
    for flag, help_text in (("--baseline", "official v0.2 run_id"), ("--baseline-judge", "its judge run_id"),
                            ("--variant", "v03-relaxed run_id"), ("--variant-judge", "its judge run_id"),
                            ("--noise", "noise-control run_id")):
        d24.add_argument(flag, required=True, help=help_text)
    # Imported here: the agent's tools import build_retriever and DEFAULT_K from this module.
    from cite_and_seek.agent import cli as agent_cli

    agent_cli.add_parser(commands)
    args = parser.parse_args()
    if args.command == "agent":
        agent_cli.run(args)
    elif args.command == "eval":
        from cite_and_seek.eval.runinfo import DirtyTreeError

        try:
            run_eval(args)
        except DirtyTreeError as error:
            sys.exit(str(error))
    elif args.command == "search":
        search(args.question, args.k)
    elif args.command == "ask":
        ask(args.question, args.k, args.generator, args.prompt_name)


def run_eval(args: argparse.Namespace) -> None:
    if args.eval_command == "check":
        from cite_and_seek.eval.check import run_check

        run_check(args.final)
    elif args.eval_command == "retrieval":
        from cite_and_seek.eval.retrieval_eval import run_retrieval

        run_retrieval(args.final)
    elif args.eval_command == "run" and args.regenerate_errors:
        # Every setting comes from the recorded run; any other flag is refused.
        others = [flag for flag, set_ in (
            ("--final", args.final), ("--closed-book", args.closed_book),
            ("--closed-book-knowledge", args.closed_book_knowledge), ("--noise-control", args.noise_control),
            ("--prompt", args.prompt_name != DEFAULT_PROMPT), ("--generator", args.generator != DEFAULT_GENERATOR),
            ("--system", args.system != "rag"),
        ) if set_]
        if others:
            sys.exit(f"--regenerate-errors takes its configuration from the run; remove {others}")
        from cite_and_seek.eval.run_stage import regenerate_errors

        regenerate_errors(args.regenerate_errors)
    elif args.eval_command == "run" and args.system == "agent":
        # The agent arm has one configuration (decision 26); no RAG variant flag applies.
        others = [flag for flag, set_ in (
            ("--closed-book", args.closed_book), ("--closed-book-knowledge", args.closed_book_knowledge),
            ("--noise-control", args.noise_control), ("--prompt", args.prompt_name != DEFAULT_PROMPT),
            ("--generator", args.generator != DEFAULT_GENERATOR),
        ) if set_]
        if others:
            sys.exit(f"--system agent takes no RAG variant flags; remove {others}")
        from cite_and_seek.eval.agent_run import run_agent

        run_agent(args.final)
    elif args.eval_command == "run":
        from cite_and_seek.eval.run_stage import run_generation

        run_generation(args.final, args.closed_book, args.generator, args.closed_book_knowledge,
                       args.prompt_name, args.noise_control)
    elif args.eval_command == "judge":
        from cite_and_seek.eval.judge_stage import run_judge

        run_judge(args.source_run, args.closed_book, args.final, args.resume,
                  args.closed_book_knowledge)
    elif args.eval_command == "incidents":
        from cite_and_seek.eval.incidents_eval import run_incidents

        run_incidents()
    elif args.eval_command == "dev-overlap":
        from cite_and_seek.eval.dev_overlap import run_dev_overlap

        run_dev_overlap()
    elif args.eval_command == "calibrate":
        from cite_and_seek.eval.calibrate import run_grade, run_score

        if args.calibrate_command == "grade":
            run_grade(args.source_run)
        else:
            run_score(args.judge_run)
    elif args.eval_command == "owner-grade":
        from cite_and_seek.eval.owner_grade import run_owner_grade

        run_owner_grade(args.variant_run, args.baseline_run)
    elif args.eval_command == "agent-grade":
        from cite_and_seek.eval.agent_grade import run_agent_grade

        run_agent_grade(args.agent_run)
    elif args.eval_command == "prose-review":
        from cite_and_seek.eval.prose_review import run_prose_review

        run_prose_review(args.rag_run, args.agent_run)
    elif args.eval_command == "compare-agent":
        from cite_and_seek.eval.compare_agent import run_compare_agent

        run_compare_agent(args.baseline, args.baseline_judge, args.variant, args.variant_judge, args.tuning_agent)
    elif args.eval_command == "decision24":
        from cite_and_seek.eval.decision24 import run_decision24

        run_decision24(args.baseline, args.baseline_judge, args.variant, args.variant_judge, args.noise)
