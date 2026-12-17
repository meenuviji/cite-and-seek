"""Generation prompt selection (decision 24): the v03-relaxed variant, stages, CLI. No live API."""

import difflib
import hashlib
import json
import sys

import pytest
from test_generation_openai import fake_openai, response

from cite_and_seek import cli
from cite_and_seek.eval import REPO_ROOT, run_stage
from cite_and_seek.eval.run_stage import run_stage_name
from cite_and_seek.generation import (DEFAULT_PROMPT, PROMPTS, SYSTEM_PROMPT,
                                      SYSTEM_PROMPT_V03_RELAXED, OpenAIGenerator, generation_config,
                                      make_generator)

OFFICIAL_V02_RUN = REPO_ROOT / "results" / "20261210T214118Z-run-c2c0cfb.json"

# Decision 24's variant, written out in full: any change to either prompt fails this test.
EXPECTED_V03_RELAXED = """\
You answer questions about the source code and documentation of an ecommerce API. The user message contains context chunks retrieved from the codebase, each in a <chunk> tag with a source file path and a line range, followed by a question.

Rules:
1. Use only information stated in the chunks. Do not use outside knowledge about this codebase, the libraries it uses, or how similar systems usually work.
2. Cite every factual claim with the chunk that supports it, in the form [path:start-end], copying the source and lines attributes exactly. Cite only chunks you used.
3. Answer if the retrieved chunks directly support the core of the answer, even if some details are missing. State plainly which parts the chunks do not support. Abstain only if no chunk supports the core answer. To abstain, reply with exactly one line and nothing else:
ABSTAIN: <one sentence stating what information is missing>
Do not combine an abstention with a partial answer.
4. Otherwise, answer directly and concisely."""


def test_variant_is_decision_24_text_exactly():
    assert SYSTEM_PROMPT_V03_RELAXED == EXPECTED_V03_RELAXED
    assert PROMPTS == {"v02": SYSTEM_PROMPT, "v03-relaxed": SYSTEM_PROMPT_V03_RELAXED}
    assert DEFAULT_PROMPT == "v02"


def test_variant_differs_only_in_the_abstention_criterion():
    changed = [line for line in difflib.ndiff(SYSTEM_PROMPT.splitlines(), SYSTEM_PROMPT_V03_RELAXED.splitlines())
               if line[:2] in ("- ", "+ ")]
    # Two v02 lines (rule 1, rule 3) replaced by two variant lines; nothing else changes.
    assert [line[:2] for line in changed] == ["- ", "+ ", "- ", "+ "]
    assert changed[0].endswith("treat the answer as not contained in the chunks.")
    assert changed[1] == "+ 1. Use only information stated in the chunks. Do not use outside knowledge about " \
                         "this codebase, the libraries it uses, or how similar systems usually work."
    assert changed[2].startswith("- 3. If the chunks do not contain enough information")
    assert changed[3].startswith("+ 3. Answer if the retrieved chunks directly support the core")


def test_default_prompt_is_the_official_v02_prompt():
    recorded = json.loads(OFFICIAL_V02_RUN.read_text(encoding="utf-8"))["config"]["generation"]
    assert generation_config("openai")["system_prompt_sha256"] == recorded["system_prompt_sha256"]


def test_generation_config_records_prompt_name_and_hash():
    config = generation_config("openai", "v03-relaxed")
    assert config["system_prompt_name"] == "v03-relaxed"
    assert config["system_prompt_sha256"] == hashlib.sha256(EXPECTED_V03_RELAXED.encode("utf-8")).hexdigest()
    assert generation_config("openai")["system_prompt_name"] == "v02"


def test_openai_sends_the_chosen_prompt_to_counting_and_generation():
    sent = []
    generator = OpenAIGenerator(fake_openai(response("Answer [a.py:1-2]"), sent=sent), prompt_name="v03-relaxed")
    generator.preflight([generator.prompt("Q?", [])])
    generator.generate("Q?", [])
    assert [path.rsplit("/", 1)[-1] for path, _ in sent] == ["input_tokens", "responses"]
    assert all(body["instructions"] == SYSTEM_PROMPT_V03_RELAXED for _, body in sent)


def test_openai_defaults_to_v02():
    assert OpenAIGenerator(fake_openai()).prompt("Q?", [])[0] == SYSTEM_PROMPT


@pytest.mark.parametrize("kwargs", [
    {"name": "haiku"}, {"name": "ollama"},
    {"name": "openai", "closed_book": True}, {"name": "openai", "knowledge": True},
])
def test_variant_refused_outside_official_rag_runs(kwargs):
    with pytest.raises(ValueError):
        make_generator(prompt_name="v03-relaxed", **kwargs)


def test_unknown_prompt_refused():
    with pytest.raises(ValueError, match="unknown prompt"):
        OpenAIGenerator(fake_openai(), prompt_name="v99")


def test_stage_names_keep_variant_and_noise_out_of_run():
    assert run_stage_name(False, False) == "run"
    assert run_stage_name(False, False, "v03-relaxed") == "relaxed"
    assert run_stage_name(False, False, "v02", noise_control=True) == "noise"
    assert run_stage_name(True, False) == "closedbook"
    assert run_stage_name(True, True) == "knowledge"


@pytest.mark.parametrize("kwargs", [
    {"prompt_name": "v03-relaxed"}, {"closed_book": True}, {"knowledge": True},
])
def test_noise_control_refuses_other_settings(kwargs, monkeypatch):
    monkeypatch.setattr(run_stage, "require_clean_tree", lambda: pytest.fail("must refuse before any work"))
    with pytest.raises(SystemExit, match="noise-control"):
        run_stage.run_generation(False, noise_control=True, **kwargs)


def test_cli_parses_prompt_and_noise_control(monkeypatch):
    seen = {}
    monkeypatch.setattr(run_stage, "run_generation", lambda *args: seen.setdefault("run", args))
    monkeypatch.setattr(cli, "ask", lambda *args: seen.setdefault("ask", args))

    monkeypatch.setattr(sys, "argv", ["cite-and-seek", "eval", "run", "--prompt", "v03-relaxed"])
    cli.main()
    monkeypatch.setattr(sys, "argv", ["cite-and-seek", "ask", "dev query?"])
    cli.main()
    assert seen["run"][-2:] == ("v03-relaxed", False)
    assert seen["ask"][-1] == "v02"

    seen.clear()
    monkeypatch.setattr(sys, "argv", ["cite-and-seek", "eval", "run", "--noise-control"])
    cli.main()
    assert seen["run"][-2:] == ("v02", True)
