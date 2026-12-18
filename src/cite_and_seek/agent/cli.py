"""Agent commands (contract sections 11 and 12): agent ask, agent gate review, agent post.

Trace routing (contract section 10): `agent ask --dev <n>` (a dev-set query, decision 7) and
`agent ask --incident <SCN-xx>` (a stripped corpus copy) write their traces to dev/traces/, which the
coding agent can read. A free-text `agent ask --question` writes its trace to reports/agent/traces/
(Read-denied to the coding agent, L14), so golden text can never reach a readable folder, whatever is
typed. Answers and approvals go under reports/agent/ and posts under reports/posted/.
"""

import argparse
import getpass
import re
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml
from dotenv import load_dotenv

from cite_and_seek.agent import gate, tools
from cite_and_seek.agent.loop import FAULTS, FINAL_TURN_FORMS, OpenAIAgentModel, run_question
from cite_and_seek.generation import GeneratorSetupError

REPO_ROOT = Path(__file__).resolve().parents[3]
CORPUS_ROOT = REPO_ROOT / "corpus"
ANSWERS_DIR = REPO_ROOT / "reports" / "agent" / "answers"
APPROVALS_DIR = REPO_ROOT / "reports" / "agent" / "approvals"
POSTED_DIR = REPO_ROOT / "reports" / "posted"
DEV_TRACES_DIR = REPO_ROOT / "dev" / "traces"
REPORTS_TRACES_DIR = REPO_ROOT / "reports" / "agent" / "traces"
# The same file and rule as `eval dev-overlap`: non-blank lines, stripped, numbered from 1.
DEV_QUERIES = REPO_ROOT / "dev" / "dev_queries.txt"
INCIDENT_ID = re.compile(r"SCN-\d{2}")


def make_model():
    # The API key is loaded into the environment at runtime only; it is never printed.
    load_dotenv(REPO_ROOT / ".env")
    return OpenAIAgentModel()


def make_retriever(corpus_root: Path):
    return tools.load_retriever(corpus_root)


def new_answer_id() -> str:
    return f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}"


def incident_query(incident_id: str, corpus_root: Path) -> tuple[str, frozenset[str]]:
    """The query from the stripped corpus copy (scenario + hypothetical_situation, decision 3),
    and the copy's own path, which the policy then refuses (contract section 4)."""
    if not INCIDENT_ID.fullmatch(incident_id):
        raise ValueError(f"incident must look like SCN-01, not {incident_id!r}")
    corpus_path = f"incidents/{incident_id}.md"
    path = corpus_root / corpus_path
    if not path.is_file():
        raise ValueError(f"no stripped copy at corpus/{corpus_path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in
                                             ("scenario", "hypothetical_situation")):
        raise ValueError(f"corpus/{corpus_path} lacks scenario or hypothetical_situation")
    query = f"{data['scenario'].strip()}\n\n{data['hypothetical_situation'].strip()}"
    return query, frozenset({corpus_path})


def dev_query(n: int) -> str:
    queries = [line.strip() for line in DEV_QUERIES.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not 1 <= n <= len(queries):
        raise ValueError(f"--dev must be between 1 and {len(queries)}")
    return queries[n - 1]


def ask(question: str | None, incident: str | None, final_turn_form: str, dev: int | None = None,
        fault: str | None = None) -> None:
    if fault is not None and dev is None and incident is None:
        sys.exit("--fault is allowed only with --dev or --incident (contract section 13)")
    excluded: frozenset[str] = frozenset()
    traces_root = REPORTS_TRACES_DIR  # free text: never a readable folder
    try:
        if dev is not None:
            question, traces_root = dev_query(dev), DEV_TRACES_DIR
        elif incident is not None:
            (question, excluded), traces_root = incident_query(incident, CORPUS_ROOT), DEV_TRACES_DIR
    except ValueError as error:
        sys.exit(str(error))
    try:
        model = make_model()
    except GeneratorSetupError as error:
        sys.exit(str(error))
    retriever = make_retriever(CORPUS_ROOT)
    answer_id = new_answer_id()
    trace_dir = traces_root / answer_id
    result = run_question(question, model=model, corpus_root=CORPUS_ROOT, retriever=retriever,
                          trace_dir=trace_dir, excluded_paths=excluded, final_turn_form=final_turn_form,
                          fault=fault)
    print(f"Answer ID: {answer_id}")
    print(f"State: {result.state}" + (f" ({result.halt_reason})" if result.halt_reason else ""))
    if fault is not None:
        print(f"Fault injection: {fault} (only {', '.join(sorted(FAULTS[fault]))} offered)")
    if result.state == "answered":
        print(result.answer)
        print("Citations: " + ", ".join(f"{c.path}:{c.start}-{c.end}" for c in result.source_citations))
    if result.state == "answered" and fault is not None:
        print("Not saved for review: a fault-injection answer is never posted")
    elif result.state == "answered":
        gate.save_answer(gate.AnswerRecord(
            answer_id=answer_id, origin="demo", question=question, answer=result.answer,
            citations=result.citations, ledger=result.ledger.entries(), steps=result.steps,
            cost_usd=result.cost_usd), ANSWERS_DIR)
        print(f"Saved for review: agent gate review {answer_id}")
    elif result.state == "abstained":
        print(f"Abstained: {result.abstain_reason}")
    print(f"Steps: {result.steps}  Cost: ${result.cost_usd:.4f}  Final-turn form: {final_turn_form}")
    print(f"Trace: {trace_dir / 'trace.jsonl'}")


def gate_review(answer_id: str, approver: str, input_fn=None) -> None:
    input_fn = input_fn or input  # looked up at call time
    try:
        displayed = gate.render_review(answer_id, answers_dir=ANSWERS_DIR, corpus_root=CORPUS_ROOT)
    except gate.GateError as error:
        sys.exit(f"cannot review: {error}")
    print(displayed.decode("utf-8"))
    decision = ""
    while decision not in gate.DECISIONS:
        decision = input_fn("Decision [approve/refuse/defer]: ").strip().lower()
    record = gate.review(answer_id, decision, approver, answers_dir=ANSWERS_DIR, corpus_root=CORPUS_ROOT,
                         approvals_dir=APPROVALS_DIR, now=datetime.now(timezone.utc))
    print(f"Recorded {record.decision} by {record.approver} at {record.decided_at} (sha256 {record.sha256[:12]})")


def post(answer_id: str) -> None:
    try:
        path = gate.post(answer_id, answers_dir=ANSWERS_DIR, corpus_root=CORPUS_ROOT,
                         approvals_dir=APPROVALS_DIR, posted_dir=POSTED_DIR)
    except gate.PostRefused as error:
        sys.exit(f"post refused: {error}")
    print(f"SIMULATED POST written to {path}")


def add_parser(commands) -> None:
    agent = commands.add_parser("agent", help="agentic search (v2.0, docs/agent-contract.md)")
    agent_commands = agent.add_subparsers(dest="agent_command", required=True)
    ask_parser = agent_commands.add_parser(
        "ask", help="run the agent on a dev-set query, an incident demo, or free text")
    source = ask_parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--dev", type=int, metavar="N", help="the Nth dev-set query (decision 7); "
                                                            "trace to dev/traces/")
    source.add_argument("--question", help="free text; trace to reports/agent/traces/ (never readable "
                                           "by the coding agent)")
    source.add_argument("--incident", help="an incident ID, e.g. SCN-01; its own copy is excluded; "
                                           "trace to dev/traces/")
    ask_parser.add_argument("--final-turn-form", choices=FINAL_TURN_FORMS, default="allowed_tools",
                            help="how the final turn is restricted (contract section 1)")
    ask_parser.add_argument("--fault", choices=tuple(FAULTS),
                            help="fault injection for the controlled failure: grep-only offers only grep, "
                                 "propose_answer and abstain; only with --dev or --incident; never saved "
                                 "for posting")
    gate_parser = agent_commands.add_parser("gate", help="human gate")
    gate_commands = gate_parser.add_subparsers(dest="gate_command", required=True)
    review_parser = gate_commands.add_parser("review", help="show an answer with its real cited lines; decide")
    review_parser.add_argument("answer_id")
    review_parser.add_argument("--approver", default=getpass.getuser(), help="default: your user name")
    post_parser = agent_commands.add_parser("post", help="write an approved answer as a SIMULATED POST")
    post_parser.add_argument("answer_id")


def run(args: argparse.Namespace) -> None:
    if args.agent_command == "ask":
        ask(args.question, args.incident, args.final_turn_form, dev=args.dev, fault=args.fault)
    elif args.agent_command == "gate":
        gate_review(args.answer_id, args.approver)
    elif args.agent_command == "post":
        post(args.answer_id)
