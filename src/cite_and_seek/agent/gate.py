"""Human gate and simulated post (contract section 11)."""

import dataclasses
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from cite_and_seek.agent import tools
from cite_and_seek.agent.ledger import READ, Entry, Ledger, content_hash
from cite_and_seek.agent.validator import Citation

DECISIONS = ("approve", "refuse", "defer")
SIMULATED_POST_HEADER = "SIMULATED POST: nothing was sent anywhere (contract section 11)."


@dataclass(frozen=True)
class AnswerRecord:
    answer_id: str
    origin: str  # "eval" (never posted) or "demo"
    question: str
    answer: str
    citations: tuple[Citation, ...]  # corpus-relative
    ledger: tuple[Entry, ...]
    steps: int
    cost_usd: float


@dataclass(frozen=True)
class ApprovalRecord:
    answer_id: str
    approver: str
    decided_at: str  # UTC, ISO 8601 with a "Z" suffix
    decision: str
    sha256: str  # of the exact bytes displayed


class GateError(Exception):
    """The answer cannot be displayed, e.g. cited file content no longer matches the ledger."""


class PostRefused(Exception):
    pass


def save_answer(record: AnswerRecord, answers_dir: Path) -> Path:
    answers_dir.mkdir(parents=True, exist_ok=True)
    path = answers_dir / f"{record.answer_id}.json"
    path.write_text(json.dumps(dataclasses.asdict(record), indent=2) + "\n", encoding="utf-8")
    return path


def load_answer(answer_id: str, answers_dir: Path) -> AnswerRecord:
    path = answers_dir / f"{answer_id}.json"
    if not path.is_file():
        raise GateError(f"no answer {answer_id!r} in {answers_dir}")
    data = json.loads(path.read_text(encoding="utf-8"))
    return AnswerRecord(
        answer_id=data["answer_id"], origin=data["origin"], question=data["question"], answer=data["answer"],
        citations=tuple(Citation(**c) for c in data["citations"]),
        ledger=tuple(Entry(**e) for e in data["ledger"]), steps=data["steps"], cost_usd=data["cost_usd"])


def _verified_lines(record: AnswerRecord, corpus_root: Path) -> dict[Citation, list[str]]:
    """The cited lines, read from the corpus files. Every read entry that overlaps a citation is
    re-read and must still match its ledger hash; every citation must lie in read ranges."""
    ledger = Ledger.from_entries(record.ledger)
    for citation in record.citations:
        if not ledger.is_read(citation.path, citation.start, citation.end):
            raise GateError(f"[{citation.path}:{citation.start}-{citation.end}] is not within lines the agent read")
        for entry in record.ledger:
            if (entry.kind == READ and entry.corpus_path == citation.path
                    and entry.start <= citation.end and citation.start <= entry.end):
                current = tools.read_file(corpus_root, entry.corpus_path, entry.start, entry.end)
                if (current.end, content_hash(current.lines)) != (entry.end, entry.sha256):
                    raise GateError(f"{entry.corpus_path}:{entry.start}-{entry.end} no longer matches the "
                                    f"content the agent read")
    return {c: list(tools.read_file(corpus_root, c.path, c.start, c.end).lines) for c in record.citations}


def render_review(answer_id: str, *, answers_dir: Path, corpus_root: Path) -> bytes:
    """The answer, the cited lines read from the corpus files (checked against the ledger
    hashes), a "Steps: N" line, and a "Cost: $X.XXXX" line."""
    record = load_answer(answer_id, answers_dir)
    try:
        cited = _verified_lines(record, corpus_root)
    except tools.ToolError as error:
        raise GateError(str(error)) from error
    out = [f"Answer ID: {record.answer_id}", f"Origin: {record.origin}", f"Question: {record.question}", "",
           "Answer:", record.answer, "", "Cited lines (read from the corpus files, checked against the ledger):"]
    for citation, lines in cited.items():
        out.append(f"[{citation.path}:{citation.start}-{citation.end}]")
        out.extend(f"{n:>5}: {line}" for n, line in enumerate(lines, start=citation.start))
    out += ["", f"Steps: {record.steps}", f"Cost: ${record.cost_usd:.4f}"]
    return ("\n".join(out) + "\n").encode("utf-8")


def _approval_paths(answer_id: str, approvals_dir: Path) -> list[Path]:
    return sorted(approvals_dir.glob(f"{answer_id}.*.json")) if approvals_dir.is_dir() else []


def review(answer_id: str, decision: str, approver: str, *, answers_dir: Path, corpus_root: Path,
           approvals_dir: Path, now: datetime) -> ApprovalRecord:
    if decision not in DECISIONS:
        raise ValueError(f"decision must be one of {DECISIONS}")
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    displayed = render_review(answer_id, answers_dir=answers_dir, corpus_root=corpus_root)
    record = ApprovalRecord(answer_id=answer_id, approver=approver,
                            decided_at=now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                            decision=decision, sha256=hashlib.sha256(displayed).hexdigest())
    approvals_dir.mkdir(parents=True, exist_ok=True)
    sequence = len(_approval_paths(answer_id, approvals_dir)) + 1
    path = approvals_dir / f"{answer_id}.{sequence:03d}.json"
    path.write_text(json.dumps(dataclasses.asdict(record), indent=2) + "\n", encoding="utf-8")
    return record


def post(answer_id: str, *, answers_dir: Path, corpus_root: Path, approvals_dir: Path,
         posted_dir: Path) -> Path:
    """Refuse without an approve record, on hash mismatch, or for an eval answer. Write a
    file under posted_dir whose header labels it a SIMULATED POST."""
    try:
        record = load_answer(answer_id, answers_dir)
    except GateError as error:
        raise PostRefused(str(error)) from error
    if record.origin == "eval":
        raise PostRefused("evaluation answers are never posted")
    paths = _approval_paths(answer_id, approvals_dir)
    if not paths:
        raise PostRefused("no approval record")
    latest = ApprovalRecord(**json.loads(paths[-1].read_text(encoding="utf-8")))
    if latest.decision != "approve":
        raise PostRefused(f"the latest decision is {latest.decision!r}, not 'approve'")
    try:
        displayed = render_review(answer_id, answers_dir=answers_dir, corpus_root=corpus_root)
    except GateError as error:
        raise PostRefused(str(error)) from error
    if hashlib.sha256(displayed).hexdigest() != latest.sha256:
        raise PostRefused("what would be posted differs from what was approved (SHA-256 mismatch)")
    posted_dir.mkdir(parents=True, exist_ok=True)
    path = posted_dir / f"{answer_id}.txt"
    header = (f"{SIMULATED_POST_HEADER}\nApproved by {latest.approver} at {latest.decided_at}; "
              f"sha256 {latest.sha256}\n\n")
    path.write_bytes(header.encode("utf-8") + displayed)
    return path
