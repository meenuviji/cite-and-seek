"""Every relative link and anchor in the course packet and top-level docs resolves.

Checked files: docs/packet/**/*.md, README.md, STRANGER-RUN.md, SOURCES.md, FRICTIONAL.md, PREDICTIONS.md, VERIFICATION.md; a file that
does not exist yet is skipped. External links (http, https, mailto) are not checked.

- A link's path must exist and stay inside the repository.
- An anchor into a Markdown file must match a heading's GitHub-style slug.
- An anchor into any other file must be a line anchor (#L12 or #L12-L20) within the file's length.
- A link into evaluation/, reports/ or .env fails without the file being opened: no test reads golden
  data or per-question reports (decision 1, L14), and documents should not point readers at them.
"""

import re
import sys
from pathlib import Path
from urllib.parse import unquote

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
TOP_LEVEL = ("README.md", "STRANGER-RUN.md", "SOURCES.md", "FRICTIONAL.md", "PREDICTIONS.md", "VERIFICATION.md")
LOCKED = ("evaluation", "reports", ".env")

FENCE = re.compile(r"^\s*(```|~~~)")
CODE_SPAN = re.compile(r"(`+)(.+?)\1")
# [text](target) or ![alt](target); text may hold one level of nested brackets; optional "title".
LINK = re.compile(r"!?\[(?:[^\[\]]|\[[^\]]*\])*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
LINE_ANCHOR = re.compile(r"L(\d+)(?:-L(\d+))?")
EXTERNAL = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def checked_files() -> list[Path]:
    files = sorted((REPO_ROOT / "docs" / "packet").rglob("*.md"))
    files += [REPO_ROOT / name for name in TOP_LEVEL]
    return [f for f in files if f.is_file()]


def prose_lines(text: str):
    """(line number, line) outside fenced code blocks."""
    fenced = None
    for number, line in enumerate(text.splitlines(), start=1):
        match = FENCE.match(line)
        if match:
            if fenced is None:
                fenced = match.group(1)
            elif match.group(1) == fenced:
                fenced = None
            continue
        if fenced is None:
            yield number, line


def github_slug(heading: str) -> str:
    """GitHub's heading anchor: rendered text, lowercased, punctuation except - and _ removed,
    spaces to hyphens."""
    text = CODE_SPAN.sub(lambda m: m.group(2), heading)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)  # links render as their text
    text = re.sub(r"(\*+|(?<!\w)_+|_+(?!\w))", "", text)  # emphasis markers
    text = text.strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors_of(markdown: Path) -> set[str]:
    seen: dict[str, int] = {}
    anchors = set()
    for _, line in prose_lines(markdown.read_text(encoding="utf-8")):
        match = HEADING.match(line)
        if not match:
            continue
        slug = github_slug(match.group(2))
        count = seen.get(slug, 0)
        anchors.add(slug if count == 0 else f"{slug}-{count}")
        seen[slug] = count + 1
    return anchors


def links_in(path: Path):
    """(line number, target) for every link outside fenced code and inline code spans."""
    for number, line in prose_lines(path.read_text(encoding="utf-8")):
        # Inline code outside link text cannot hold a link; inside link text it is harmless.
        stripped = CODE_SPAN.sub(lambda m: "x" * len(m.group(0)), line)
        for match in LINK.finditer(stripped):
            start, end = match.span(1)
            yield number, line[start:end]


def problem(source: Path, target: str) -> str | None:
    if EXTERNAL.match(target):
        return None
    path_part, _, anchor = target.partition("#")
    path_part = unquote(path_part)
    resolved = (source.parent / path_part).resolve() if path_part else source.resolve()
    if not resolved.is_relative_to(REPO_ROOT):
        return "points outside the repository"
    relative = resolved.relative_to(REPO_ROOT)
    if relative.parts and relative.parts[0] in LOCKED:
        return "points into a locked path (evaluation/, reports/ or .env)"
    if not resolved.exists():
        return "path does not exist"
    if not anchor:
        return None
    if resolved.is_dir():
        return "anchor on a directory"
    if resolved.suffix.lower() == ".md":
        return None if anchor in anchors_of(resolved) else f"no heading with anchor #{anchor}"
    match = LINE_ANCHOR.fullmatch(anchor)
    if match is None:
        return f"anchor #{anchor} is not a line anchor (#L12 or #L12-L20)"
    first, last = int(match.group(1)), int(match.group(2) or match.group(1))
    n_lines = len(resolved.read_text(encoding="utf-8").splitlines())
    if not 1 <= first <= last <= n_lines:
        return f"lines {first}-{last} outside the file's {n_lines} lines"
    return None


@pytest.mark.parametrize("doc", checked_files(), ids=lambda p: p.relative_to(REPO_ROOT).as_posix())
def test_every_relative_link_and_anchor_resolves(doc):
    broken = [f"{doc.relative_to(REPO_ROOT)}:{number}: ({target}) {reason}"
              for number, target in links_in(doc) if (reason := problem(doc, target))]
    assert not broken, "\n".join(broken)


def test_slugs_follow_github_rules():
    assert github_slug("27. Frozen v2.0 agent configuration") == "27-frozen-v20-agent-configuration"
    assert github_slug("11. Human gate (`gate.py`)") == "11-human-gate-gatepy"
    assert github_slug("Optional: run the agent (needs your own OpenAI API key)") == \
        "optional-run-the-agent-needs-your-own-openai-api-key"
    assert github_slug("4. SCN-05: approve, change one character, then post") == \
        "4-scn-05-approve-change-one-character-then-post"


def test_problem_detects_each_kind_of_broken_link(tmp_path, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "REPO_ROOT", tmp_path)
    (tmp_path / "doc.md").write_text("# Title\n\n## Second part\n", encoding="utf-8")
    (tmp_path / "code.py").write_text("a\nb\nc\n", encoding="utf-8")
    source = tmp_path / "doc.md"
    assert problem(source, "code.py#L2-L3") is None
    assert problem(source, "doc.md#second-part") is None
    assert problem(source, "#title") is None
    assert problem(source, "https://example.com/x#y") is None
    assert "does not exist" in problem(source, "missing.md")
    assert "no heading" in problem(source, "doc.md#third-part")
    assert "outside the file" in problem(source, "code.py#L3-L4")
    assert "not a line anchor" in problem(source, "code.py#top")
    assert "outside the repository" in problem(source, "../elsewhere.md")
    assert "locked path" in problem(source, "reports/x.txt")


def test_links_in_fenced_code_and_inline_code_are_ignored(tmp_path):
    doc = tmp_path / "doc.md"
    doc.write_text("```\n[a](missing.md)\n```\nSee `[b](missing.md)` and [c](real.md).\n", encoding="utf-8")
    assert list(links_in(doc)) == [(4, "real.md")]
