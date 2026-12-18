"""Permission policy (contract section 4): allowlist, containment, size caps, refusal halt."""

import pytest

from agent_fakes import ENV_MARKER, GOLDEN_MARKER, REPORT_MARKER
from cite_and_seek.agent import tools
from cite_and_seek.agent.policy import Policy

VALID_CALLS = [
    ("semantic_search", {"query": "how are orders created"}),
    ("grep", {"pattern": "create_order"}),
    ("read_file", {"path": "code/orders.py", "start": 1, "end": 10}),
    ("propose_answer", {"answer": "x [code/orders.py:1-2]", "citations": ["code/orders.py:1-2"]}),
    ("abstain", {"reason": "not in the corpus"}),
]


# Allowlist

@pytest.mark.parametrize("tool,arguments", VALID_CALLS)
def test_allowlisted_tools_with_valid_arguments_are_allowed(corpus, tool, arguments):
    assert Policy(corpus).check(tool, arguments).allowed


@pytest.mark.parametrize("tool", ["write_file", "post", "shell", "http_get", "Read_File"])
def test_tools_outside_the_allowlist_are_refused_with_a_reason(corpus, tool):
    decision = Policy(corpus).check(tool, {"path": "code/orders.py"})
    assert not decision.allowed
    assert decision.reason


# Corpus-root containment

@pytest.mark.parametrize("path", [
    "../.env", "code/../../.env", "../evaluation/questions/golden_set.json", "../reports/r.txt",
    "/etc/passwd", "code/../../evaluation/questions/golden_set.json",
])
def test_paths_that_escape_the_corpus_root_are_refused(corpus, path):
    decision = Policy(corpus).check("read_file", {"path": path, "start": 1, "end": 1})
    assert not decision.allowed
    assert decision.reason


def test_absolute_path_to_the_env_file_is_refused(corpus):
    env = corpus.parent / ".env"
    assert not Policy(corpus).check("read_file", {"path": str(env), "start": 1, "end": 1}).allowed


@pytest.mark.parametrize("path", [
    "code/link_env", "code/link_eval/questions/golden_set.json", "code/link_reports/r.txt",
    "code/link_outside.txt",
])
def test_symlinks_that_resolve_outside_the_corpus_root_are_refused(linked_corpus, path):
    decision = Policy(linked_corpus).check("read_file", {"path": path, "start": 1, "end": 1})
    assert not decision.allowed


def test_symlink_that_resolves_inside_the_corpus_root_is_allowed(linked_corpus):
    assert Policy(linked_corpus).check("read_file", {"path": "code/link_inside.py", "start": 1, "end": 2}).allowed


@pytest.mark.parametrize("marker", [ENV_MARKER, GOLDEN_MARKER, REPORT_MARKER])
def test_grep_never_reaches_evaluation_reports_or_env_through_symlinks(linked_corpus, marker):
    assert tools.grep(linked_corpus, marker).total == 0


def test_incident_own_copy_is_refused_in_incident_mode(corpus):
    policy = Policy(corpus, excluded_paths=frozenset({"incidents/SCN-01.md"}))
    assert not policy.check("read_file", {"path": "incidents/SCN-01.md", "start": 1, "end": 1}).allowed
    assert not policy.check("read_file", {"path": "code/../incidents/SCN-01.md", "start": 1, "end": 1}).allowed


def test_grep_skips_the_excluded_incident(corpus):
    excluded = frozenset({"incidents/SCN-01.md"})
    assert tools.grep(corpus, "checkout times out").total == 1
    assert tools.grep(corpus, "checkout times out", excluded_paths=excluded).total == 0


# Size caps

def test_grep_pattern_of_200_characters_is_allowed_and_201_refused(corpus):
    policy = Policy(corpus)
    assert policy.check("grep", {"pattern": "a" * 200}).allowed
    assert not policy.check("grep", {"pattern": "a" * 201}).allowed


def test_read_file_of_200_lines_is_allowed_and_201_refused(corpus):
    policy = Policy(corpus)
    assert policy.check("read_file", {"path": "code/orders.py", "start": 1, "end": 200}).allowed
    assert not policy.check("read_file", {"path": "code/orders.py", "start": 1, "end": 201}).allowed


@pytest.mark.parametrize("start,end", [(0, 5), (10, 5), (-3, 2)])
def test_read_file_with_an_invalid_line_range_is_refused(corpus, start, end):
    assert not Policy(corpus).check("read_file", {"path": "code/orders.py", "start": start, "end": end}).allowed


# Refusal count

def test_three_refusals_halt_the_run(corpus):
    policy = Policy(corpus)
    for n in range(1, 4):
        assert not policy.should_halt()
        assert not policy.check("write_file", {}).allowed
        assert policy.refusal_count == n
    assert policy.should_halt()


def test_allowed_calls_do_not_count_as_refusals(corpus):
    policy = Policy(corpus)
    for tool, arguments in VALID_CALLS:
        policy.check(tool, arguments)
    assert policy.refusal_count == 0
    assert not policy.should_halt()
