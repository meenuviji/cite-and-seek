"""LLM judge (decision 14): Gemini Flash, temperature 0, JSON-schema response.

The judge compares a candidate answer with the reference answer and its
expected facts. It measures agreement with the reference, not faithfulness to
retrieved chunks (decision 18). It is uncalibrated in v0.2 (sprint deviation):
every number it produces is labeled as such.
"""

import json
import random
import sys
import time
from dataclasses import dataclass, replace
from datetime import date
from typing import Protocol

import httpx
from google import genai
from google.genai import errors, types

JUDGE_MODEL_ID = "gemini-3.6-flash"  # 3.8 and 3.7 were unavailable (503) on 2026-10-26; decision 19
JUDGE_TEMPERATURE = 0.0
LABELS = ("correct", "partial", "incorrect")
MAX_ATTEMPTS = 6
BASE_DELAY_S = 2.0
# Without a timeout a stalled request waits forever; a timed-out request is retried.
REQUEST_TIMEOUT_MS = 60_000

# Judge cost (decision 14, 2026-12-16 judge-cost amendment). gemini-3.6-flash, Standard tier,
# USD per million tokens; the output price includes thinking tokens. Every row is as stated
# on Google's official pricing page; "from"/"until" are inclusive UTC dates.
PRICING_SOURCE = {"source_url": "https://ai.google.dev/gemini-api/docs/pricing",
                  "served_from": "https://aistudio.google.com/docs/pricing",
                  "accessed": "2026-12-16"}
JUDGE_PRICES = (
    {"id": "through-2026-12-31", "from": None, "until": "2026-12-31",
     "input": 0.75, "cached_input": 0.075, "output": 3.75, **PRICING_SOURCE},
    {"id": "from-2027-01-01", "from": "2027-01-01", "until": None,
     "input": 1.50, "cached_input": 0.15, "output": 7.50, **PRICING_SOURCE},
)
# Refuse any judge run whose upper-bound cost exceeds this; separate from the generator's.
JUDGE_COST_LIMIT_USD = 20.00

JUDGE_SYSTEM_PROMPT = """\
You grade a candidate answer to a question about a software codebase against a reference answer and a list of expected facts, written by an expert who verified them by reading the code. Judge only whether the candidate's factual content agrees with the reference.

Check the candidate against each expected fact in turn: is the fact stated in the candidate, missing from it, or contradicted by it?

Labels:
- correct: states every expected fact and nothing that contradicts the reference.
- partial: states some expected facts and misses others, with no contradictions.
- incorrect: contradicts the reference or an expected fact, or states none of the expected facts.

Extra details not in the reference do not lower the grade unless they contradict it. Ignore style, length, and citations.
Respond with JSON only: {"label": "correct" | "partial" | "incorrect", "reason": "<one sentence>"}"""

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "label": {"type": "string", "enum": list(LABELS)},
        "reason": {"type": "string"},
    },
    "required": ["label", "reason"],
}


@dataclass(frozen=True)
class JudgeUsage:
    """Tokens one judge response reported. cached is part of prompt; thoughts are billed as output."""
    prompt_tokens: int
    cached_tokens: int
    output_tokens: int
    thoughts_tokens: int

    @classmethod
    def from_response(cls, response) -> "JudgeUsage":
        meta = response.usage_metadata
        return cls(prompt_tokens=meta.prompt_token_count or 0,
                   cached_tokens=meta.cached_content_token_count or 0,
                   output_tokens=meta.candidates_token_count or 0,
                   thoughts_tokens=meta.thoughts_token_count or 0)


@dataclass(frozen=True)
class Verdict:
    label: str
    reason: str
    usage: JudgeUsage | None = None


class JudgeError(RuntimeError):
    """The judge returned something other than a valid verdict."""

    usage: JudgeUsage | None = None  # set when a billed response failed to parse


def price_for(day: date) -> dict:
    """The JUDGE_PRICES row in effect on a UTC date."""
    iso = day.isoformat()
    for row in JUDGE_PRICES:
        if (row["from"] is None or iso >= row["from"]) and (row["until"] is None or iso <= row["until"]):
            return row
    raise ValueError(f"no judge price in effect on {iso}")


def judge_cost_usd(usage: JudgeUsage, price: dict) -> float:
    return ((usage.prompt_tokens - usage.cached_tokens) * price["input"]
            + usage.cached_tokens * price["cached_input"]
            + (usage.output_tokens + usage.thoughts_tokens) * price["output"]) / 1e6


def upper_bound_usd(input_counts: list[int], output_limit: int, price: dict) -> float:
    """Every input token uncached, every response at the model's maximum output."""
    return sum(n * price["input"] + output_limit * price["output"] for n in input_counts) / 1e6


class Judge(Protocol):
    def grade(self, question: str, reference: str, facts: tuple[str, ...],
              candidate: str) -> Verdict: ...

    def count_input_tokens(self, text: str) -> int: ...

    def output_token_limit(self) -> int: ...


def build_judge_message(question: str, reference: str, facts: tuple[str, ...],
                        candidate: str) -> str:
    fact_lines = "\n".join(f"- {fact}" for fact in facts) or "- (none listed)"
    return (f"<question>\n{question}\n</question>\n\n"
            f"<reference_answer>\n{reference}\n</reference_answer>\n\n"
            f"<expected_facts>\n{fact_lines}\n</expected_facts>\n\n"
            f"<candidate_answer>\n{candidate}\n</candidate_answer>")


def is_retryable(error: errors.APIError) -> bool:
    return error.code == 429 or (error.code is not None and error.code >= 500)


class GeminiJudge:
    def __init__(self, client: genai.Client | None = None, model: str = JUDGE_MODEL_ID) -> None:
        self.client = client or genai.Client(
            http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS))
        self.model = model
        self.config = types.GenerateContentConfig(
            temperature=JUDGE_TEMPERATURE,
            system_instruction=JUDGE_SYSTEM_PROMPT,
            response_mime_type="application/json",
            response_schema=RESPONSE_SCHEMA,
        )

    def grade(self, question: str, reference: str, facts: tuple[str, ...],
              candidate: str) -> Verdict:
        contents = build_judge_message(question, reference, facts, candidate)
        for attempt in range(MAX_ATTEMPTS):
            try:
                response = self.client.models.generate_content(
                    model=self.model, contents=contents, config=self.config)
            except (errors.APIError, httpx.TimeoutException) as error:
                retryable = isinstance(error, httpx.TimeoutException) or is_retryable(error)
                if not retryable or attempt == MAX_ATTEMPTS - 1:
                    raise
                # Exponential backoff with jitter, for per-minute rate limits and transient
                # server errors (decision 14, 2026-12-16 billing-tier amendment).
                delay = BASE_DELAY_S * 2 ** attempt + random.uniform(0, 1)
                code = getattr(error, "code", "timeout")
                print(f"    judge: {code}, retry {attempt + 1}/{MAX_ATTEMPTS - 1} in {delay:.0f}s",
                      file=sys.stderr, flush=True)
                time.sleep(delay)
                continue
            usage = JudgeUsage.from_response(response)
            try:
                verdict = parse_verdict(response.text)
            except JudgeError as error:
                error.usage = usage
                raise
            return replace(verdict, usage=usage)
        raise JudgeError("unreachable")

    def count_input_tokens(self, text: str) -> int:
        """Tokens in text as plain contents. The Gemini API's count_tokens rejects
        system_instruction, so callers count the system prompt as text and add it."""
        return self.client.models.count_tokens(model=self.model, contents=text).total_tokens

    def output_token_limit(self) -> int:
        return self.client.models.get(model=self.model).output_token_limit


def parse_verdict(text: str | None) -> Verdict:
    try:
        data = json.loads(text or "")
    except json.JSONDecodeError as error:
        raise JudgeError("judge response is not JSON") from error
    if data.get("label") not in LABELS or not isinstance(data.get("reason"), str):
        raise JudgeError("judge response has no valid label and reason")
    return Verdict(data["label"], data["reason"])
