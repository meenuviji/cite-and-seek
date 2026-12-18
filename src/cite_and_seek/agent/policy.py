"""Permission policy, enforced before every call (contract section 4). Stub."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str | None = None  # set on every refusal; written to the trace


class Policy:
    """Tool allowlist, corpus-root containment (canonicalized, symlinks resolved), size caps.

    `excluded_paths` holds corpus-relative paths refused for every tool (incident mode:
    the incident's own corpus/incidents/SCN-xx.md, contract section 4).
    """

    def __init__(self, corpus_root: Path, *, excluded_paths: frozenset[str] = frozenset()) -> None:
        raise NotImplementedError

    def check(self, tool: str, arguments: dict) -> Decision:
        """Allow or refuse one call. A refusal increments refusal_count."""
        raise NotImplementedError

    @property
    def refusal_count(self) -> int:
        raise NotImplementedError

    def should_halt(self) -> bool:
        """True once three calls in this run have been refused."""
        raise NotImplementedError
