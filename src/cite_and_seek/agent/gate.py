"""Human gate and simulated post (contract section 11). Stub."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from cite_and_seek.agent.ledger import Entry
from cite_and_seek.agent.validator import Citation

DECISIONS = ("approve", "refuse", "defer")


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
    raise NotImplementedError


def render_review(answer_id: str, *, answers_dir: Path, corpus_root: Path) -> bytes:
    """The answer, the cited lines read from the corpus files (checked against the ledger
    hashes), a "Steps: N" line, and a "Cost: $X.XXXX" line."""
    raise NotImplementedError


def review(answer_id: str, decision: str, approver: str, *, answers_dir: Path, corpus_root: Path,
           approvals_dir: Path, now: datetime) -> ApprovalRecord:
    raise NotImplementedError


def post(answer_id: str, *, answers_dir: Path, corpus_root: Path, approvals_dir: Path,
         posted_dir: Path) -> Path:
    """Refuse without an approve record, on hash mismatch, or for an eval answer. Write a
    file under posted_dir whose header labels it a SIMULATED POST."""
    raise NotImplementedError
