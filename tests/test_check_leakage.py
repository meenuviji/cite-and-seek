"""scripts/check_leakage.py (decision 1 amendment). Synthetic strings only: no golden or incident data."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_leakage.py"
spec = importlib.util.spec_from_file_location("check_leakage", SCRIPT)
check_leakage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_leakage)  # imports only; main() is not run

NEEDLE = {"Q900": "Which status transitions does the order service allow?"}


def test_verbatim_copy_is_found():
    corpus = {"docs/notes.md": "intro\nWhich status transitions does the order service allow?\noutro"}
    assert check_leakage.find_leaks(NEEDLE, corpus) == [("Q900", "docs/notes.md")]


def test_case_and_whitespace_variant_is_found():
    corpus = {"code/x.py": "WHICH status   transitions does\nthe order\tservice ALLOW?"}
    assert check_leakage.find_leaks(NEEDLE, corpus) == [("Q900", "code/x.py")]


def test_paraphrase_is_not_found():
    corpus = {"docs/notes.md": "The order service permits these status changes: pending to paid, paid to shipped."}
    assert check_leakage.find_leaks(NEEDLE, corpus) == []


def test_every_match_is_reported_by_id_and_path_in_sorted_order():
    needles = {"Q901": "alpha beta", "SCN-01:expected_answer": "gamma delta"}
    corpus = {"b.md": "Alpha  Beta", "a.md": "gamma\ndelta and alpha beta"}
    assert check_leakage.find_leaks(needles, corpus) == [
        ("Q901", "a.md"), ("Q901", "b.md"), ("SCN-01:expected_answer", "a.md")]


def test_main_refuses_inside_a_claude_code_session_before_loading_anything(monkeypatch, capsys):
    def must_not_load(*args, **kwargs):
        raise AssertionError("golden or incident data was loaded")
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setattr(check_leakage, "load_golden", must_not_load)
    monkeypatch.setattr(check_leakage, "load_incidents", must_not_load)
    assert check_leakage.main() == 2
    assert "refused" in capsys.readouterr().out
