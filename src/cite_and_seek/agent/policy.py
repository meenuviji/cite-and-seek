"""Permission policy, enforced before every call (contract section 4)."""

from dataclasses import dataclass
from pathlib import Path

ALLOWED_TOOLS = frozenset({"semantic_search", "grep", "read_file", "propose_answer", "abstain"})
GREP_MAX_PATTERN_CHARS = 200
READ_MAX_LINES = 200
MAX_REFUSALS = 3


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str | None = None  # set on every refusal; written to the trace


def resolve_in_corpus(corpus_root: Path, path: str) -> str | None:
    """The corpus-relative POSIX path that `path` canonicalizes to, symlinks resolved, or None if it
    lands outside the corpus root or on a hidden part (the corpus loader skips those too)."""
    root = corpus_root.resolve()
    resolved = (root / path).resolve()
    if not resolved.is_relative_to(root):
        return None
    relative = resolved.relative_to(root)
    if not relative.parts or any(part.startswith(".") for part in relative.parts):
        return None
    return relative.as_posix()


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


class Policy:
    """Tool allowlist, corpus-root containment (canonicalized, symlinks resolved), size caps.

    `excluded_paths` holds corpus-relative paths refused for every tool (incident mode:
    the incident's own corpus/incidents/SCN-xx.md, contract section 4).
    """

    def __init__(self, corpus_root: Path, *, excluded_paths: frozenset[str] = frozenset(),
                 allowed_tools: frozenset[str] = ALLOWED_TOOLS) -> None:
        """`allowed_tools` narrows the allowlist for a fault-injection run (contract section 13); it
        can never widen it."""
        if not allowed_tools <= ALLOWED_TOOLS:
            raise ValueError(f"tools outside the allowlist: {sorted(allowed_tools - ALLOWED_TOOLS)}")
        self.allowed_tools = frozenset(allowed_tools)
        self.corpus_root = Path(corpus_root).resolve()
        self.excluded_paths = frozenset(excluded_paths)
        self._refusals = 0

    def check(self, tool: str, arguments: dict) -> Decision:
        """Allow or refuse one call. A refusal increments refusal_count."""
        reason = self._refusal_reason(tool, arguments)
        if reason is None:
            return Decision(True)
        self._refusals += 1
        return Decision(False, reason)

    @property
    def refusal_count(self) -> int:
        return self._refusals

    def should_halt(self) -> bool:
        """True once three calls in this run have been refused."""
        return self._refusals >= MAX_REFUSALS

    def _refusal_reason(self, tool: str, arguments: dict) -> str | None:
        if tool not in ALLOWED_TOOLS:
            return f"tool {tool!r} is not on the allowlist"
        if tool not in self.allowed_tools:
            return f"tool {tool!r} is not offered in this run (fault injection)"
        if not isinstance(arguments, dict):
            return "arguments must be an object"
        if tool == "semantic_search":
            if not isinstance(arguments.get("query"), str) or not arguments["query"].strip():
                return "query must be a non-empty string"
        elif tool == "grep":
            pattern = arguments.get("pattern")
            if not isinstance(pattern, str) or not pattern:
                return "pattern must be a non-empty string"
            if len(pattern) > GREP_MAX_PATTERN_CHARS:
                return f"pattern is {len(pattern)} characters; the cap is {GREP_MAX_PATTERN_CHARS}"
        elif tool == "read_file":
            return self._read_file_reason(arguments)
        elif tool == "propose_answer":
            citations = arguments.get("citations")
            if not isinstance(arguments.get("answer"), str):
                return "answer must be a string"
            if not isinstance(citations, list) or not all(isinstance(c, str) for c in citations):
                return "citations must be a list of strings"
        elif tool == "abstain":
            if not isinstance(arguments.get("reason"), str):
                return "reason must be a string"
        return None

    def _read_file_reason(self, arguments: dict) -> str | None:
        path, start, end = arguments.get("path"), arguments.get("start"), arguments.get("end")
        if not isinstance(path, str) or not path:
            return "path must be a non-empty string"
        if not (_is_int(start) and _is_int(end)):
            return "start and end must be integers"
        if start < 1 or end < start:
            return f"invalid line range {start}-{end}"
        if end - start + 1 > READ_MAX_LINES:
            return f"range is {end - start + 1} lines; the cap is {READ_MAX_LINES}"
        relative = resolve_in_corpus(self.corpus_root, path)
        if relative is None:
            return f"path {path!r} is outside the corpus root"
        if relative in self.excluded_paths:
            return f"path {relative!r} is excluded in this mode"
        return None
