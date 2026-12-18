"""Owner-run leakage check (decision 1 amendment, L6 exception; agent contract section 13).

Searches every corpus file for the text of each golden question (both splits) and each
incident expected answer. It prints only counts and IDs, never golden or incident text, and
exits 1 if any text is found. Matching is case-insensitive, with runs of whitespace collapsed
on both sides, so a copy re-wrapped across lines is still found. It finds verbatim copies only,
not paraphrases.

Only the owner runs it, in their own terminal: it refuses to start inside a Claude Code session.

    uv run python scripts/check_leakage.py
"""

import os
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from cite_and_seek.corpus import list_corpus_paths  # noqa: E402
from cite_and_seek.eval.golden import load_golden  # noqa: E402
from cite_and_seek.eval.incidents import load_incidents  # noqa: E402

CORPUS_ROOT = REPO_ROOT / "corpus"
WHITESPACE = re.compile(r"\s+")


def normalize(text: str) -> str:
    return WHITESPACE.sub(" ", text).strip().casefold()


def find_leaks(needles: dict[str, str], corpus: dict[str, str]) -> list[tuple[str, str]]:
    """(needle ID, corpus path) for every normalized needle found in a normalized corpus file."""
    files = {path: normalize(text) for path, text in corpus.items()}
    return [(needle_id, path) for needle_id, needle in sorted(needles.items())
            for path, text in sorted(files.items()) if normalize(needle) in text]


def main() -> int:
    if os.environ.get("CLAUDECODE"):
        print("refused: the leakage check is owner-run only (decision 1); run it in your own terminal")
        return 2
    needles = {q.id: q.question for q in load_golden(final=False) + load_golden(final=True)}
    golden_count = len(needles)
    incidents = load_incidents()
    needles.update({f"{i.id}:expected_answer": i.expected_answer for i in incidents})
    corpus = {path: (CORPUS_ROOT / path).read_text(encoding="utf-8")
              for path in list_corpus_paths(CORPUS_ROOT)}

    leaks = find_leaks(needles, corpus)
    print(f"corpus files searched: {len(corpus)}")
    print(f"golden questions checked: {golden_count}; incident expected answers checked: {len(incidents)}")
    print(f"matches: {len(leaks)}")
    for needle_id, path in leaks:
        print(f"  {needle_id} found in corpus/{path}")
    print("PASS" if not leaks else "FAIL")
    return 0 if not leaks else 1


if __name__ == "__main__":
    sys.exit(main())
