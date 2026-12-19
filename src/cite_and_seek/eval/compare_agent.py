"""`cite-and-seek eval compare-agent`: apply decision 26 to an agent run against frozen RAG v1.0.

Reads committed aggregates and IDs in results/ (L15), the owner's files (prose-refusal review and owner-check
labels: keys, IDs, and labels only), the sub-claim run's answer rows (tool counts and file paths only), and
decision 26's own text in docs/decisions.md. Every threshold, baseline, sub-claim ID, deciding file, and the
noise-floor statement is parsed from that text at run time; the parsed lines are pinned by SHA-256, so an
edit to any of them stops the report. Never reads answer text, judge reasons, or the golden set. Terminal
output and the results file hold counts and question IDs only (L7).

Held-out mode (both arms on the held-out split) gives decision 26's verdict:
- correctness uses judge labels, with every prose refusal (the owner's review, both arms) made not correct;
  the RAG baseline is recomputed under that rule and reported beside the stated one (2026-12-18 amendment);
- halted agent runs are not correct and are reported by reason; the incorrect guard counts the judge label
  `incorrect` only; only `abstain()` on an unanswerable question is a correct abstention;
- the verdict is the paired gain (agent correct minus RAG correct) against the amendment's tiers.
- sub-claims come from the final tuning agent run (`--tuning-agent`), whose owner check must be complete.

Tuning mode reports the same tables for a tuning agent run against the official tuning baseline, with the
guards as information only and no verdict (decision 26's verdict is held-out only), no prose review (it
covers held-out answers), sub-claims from the run itself, and judge agreement on the owner-check sample,
reported separately for the random sample and the sub-claim additions.

It refuses ("no report") unless every input is what decision 26 requires.
"""

import hashlib
import json
import re
import statistics
import sys
from pathlib import Path

from cite_and_seek.agent.loop import HALT_REASONS
from cite_and_seek.eval import agent_grade
from cite_and_seek.eval.calibrate import confusion, labels_path
from cite_and_seek.eval.decision24 import JUDGE_IDENTITY_KEYS, paired
from cite_and_seek.eval.judge import LABELS
from cite_and_seek.eval.prose_review import review_dir
from cite_and_seek.eval.runinfo import REPORTS_DIR, RESULTS_DIR, new_run_id, require_clean_tree, write_results
from cite_and_seek.eval.stats import proportion
from cite_and_seek.generation import OPENAI_MODEL_ID, PROMPTS
from cite_and_seek.path_map import UnmappedPathError, to_source_path

# Every line of decision 26 this report relies on, each matched exactly once, in this order.
PATTERNS = {
    "subclaim_a": r"^- \*\*\(a\) `read_file` recovers chunk-boundary failures\.\*\* In these, the golden file was in "
                  r"the top 5, but the deciding code was in no retrieved chunk\. They are (Q\d+), (Q\d+), and "
                  r"(Q\d+) \(`[^`]+`, `([^`:]+):\d+`\) and (Q\d+) \(`[^`]+`, defined at `([^`:]+):\d+`\)\.$",
    "subclaim_b": r"^- \*\*\(b\) `grep` lets the agent answer absence questions,\*\* which a fixed top-5 retrieval "
                  r"cannot establish: (Q\d+)\.$",
    "halted_against": r"^- Runs halted for ((?:`\w+`, )+)or `(\w+)` count against the agent on answerable "
                      r"questions, and are not correct abstentions on unanswerable ones\.$",
    "api_error": r"^- Runs halted for `api_error` are infrastructure errors, not agent outcomes\. The only remedy "
                 r"is regenerating those question IDs alone with identical configuration, as decision 24's "
                 r"amendment allows, never a full rerun\. Their count is reported\.$",
    "prose_rule": r"^- \*\*Rule:\*\* a `propose_answer\(\)` that states the evidence is insufficient never counts as "
                  r"correct or as a recovery\. It is listed next to false abstentions\.$",
    "primary": r"^\*\*Primary metric:\*\* Judged correct on the (\d+) held-out answerable questions, paired against "
               r"v1\.0\. The v1\.0 baseline is (\d+)/(\d+): ((?:Q\d+, )+)and (Q\d+)\.$",
    "guard_incorrect": r"^- Judged incorrect must not rise by more than (\d+)\. The baseline is (\d+)/(\d+) "
                       r"\(([^)]*)\), so the limit is (\d+)/(\d+)\.$",
    "guard_abstention": r"^- Correct abstentions on unanswerable questions must not fall by more than (\d+)\. The "
                        r"baseline is (\d+)/(\d+), so the floor is (\d+)/(\d+)\.$",
    "citation": r"^- Ledger-verified citation validity is reported\.$",
    "verdict_original": r"^\*\*Verdict:\*\* Three tiers on the held-out primary metric, against the baseline of "
                        r"5/9:$",
    "noise": r"^\*\*Noise floor:\*\* (.+)$",
    "amend_prose": r"^- \*\*Prose refusals in both arms:\*\* the prose-refusal rule applies to both arms when the "
                   r"paired comparison is computed\. A prose refusal is never correct in either arm\. The RAG "
                   r"baseline is recomputed under this rule from the owner's prose-refusal review\..*$",
    "amend_gain": r"^- \*\*Verdict tiers as paired gains:\*\* the gain is the agent's judged-correct count minus "
                  r"the RAG arm's, on the 9 held-out answerable questions, both computed under the prose-refusal "
                  r"rule\.$",
    "supported": r"^  - \*\*Supported:\*\* a gain of at least (\d+), and both guards hold\.$",
    "inconclusive": r"^  - \*\*Inconclusive:\*\* a gain of (\d+) or (\d+), and both guards hold\.$",
    "not_supported": r"^  - \*\*Not supported:\*\* no gain, or either guard fails\.$",
    "amend_reporting": r"^- \*\*Reporting:\*\* `eval compare-agent` reports both the stated baseline \(5/9\) and the "
                       r"recomputed baseline\.$",
    "q015": r"^- \*\*Q015 sub-claim measure:\*\* for the absence question, report whether `grep` was called and how "
            r"many times, since no single file holds an absence\.$",
    "incorrect_guard": r"^- \*\*Incorrect guard:\*\* counts the judge label `incorrect` only\. Halted runs count as "
                       r"not correct in the primary metric and are reported by reason, but are not added to the "
                       r"guard, so a single failure is never counted twice\.$",
}
PINNED_TEXT_SHA256 = "c38ebfbb500e9c0828c06f3ee5196d3d600d5ec351f82f365d9cd6882956bb11"


class NoReport(RuntimeError):
    """An input is not what decision 26 requires; nothing is reported."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise NoReport(message)


def _ids(listed: str, last: str) -> list[str]:
    return sorted([*(i.strip() for i in listed.split(",") if i.strip()), last])


def matched_lines(section: str) -> dict[str, re.Match]:
    found = {}
    for name, pattern in PATTERNS.items():
        matches = list(re.finditer(pattern, section, flags=re.MULTILINE))
        require(len(matches) == 1, f"decision 26 text for {name} is missing or changed")
        found[name] = matches[0]
    return found


def load_rule(path: Path | None = None) -> dict:
    """Thresholds, baselines, sub-claims, and the noise-floor statement, parsed from decision 26."""
    try:
        section = agent_grade.decision26_section(path)
    except agent_grade.RuleError as error:
        raise NoReport(str(error)) from error
    m = matched_lines(section)
    pinned = "\n".join(match.group(0) for match in m.values())
    require(hashlib.sha256(pinned.encode("utf-8")).hexdigest() == PINNED_TEXT_SHA256,
            "decision 26 text has changed since it was preregistered")
    a, p = m["subclaim_a"].groups(), m["primary"].groups()
    gi, ga = m["guard_incorrect"].groups(), m["guard_abstention"].groups()
    rule = {
        "subclaim_a": {a[0]: a[3], a[1]: a[3], a[2]: a[3], a[4]: a[5]},  # ID -> deciding source file
        "subclaim_b": m["subclaim_b"].group(1),
        "halt_reasons_against": sorted([*re.findall(r"`(\w+)`", m["halted_against"].group(1)),
                                        m["halted_against"].group(2)]),
        "n_answerable": int(p[0]),
        "baseline_correct": (int(p[1]), int(p[2]), _ids(p[3], p[4])),
        "incorrect_max_rise": int(gi[0]),
        "baseline_incorrect": (int(gi[1]), int(gi[2]), sorted(i.strip() for i in gi[3].split(","))),
        "incorrect_limit": (int(gi[4]), int(gi[5])),
        "abstention_max_fall": int(ga[0]),
        "baseline_correct_abstention": (int(ga[1]), int(ga[2])),
        "abstention_floor": (int(ga[3]), int(ga[4])),
        "supported_min_gain": int(m["supported"].group(1)),
        "inconclusive_gains": [int(g) for g in m["inconclusive"].groups()],
        "noise_floor": m["noise"].group(1),
        "pinned_text_sha256": PINNED_TEXT_SHA256,
    }
    # The stated numbers must agree with each other.
    require(rule["baseline_correct"][1] == rule["baseline_incorrect"][1] == rule["n_answerable"]
            == rule["incorrect_limit"][1], "decision 26's answerable denominators disagree")
    require(rule["incorrect_limit"][0] == rule["baseline_incorrect"][0] + rule["incorrect_max_rise"],
            "decision 26's incorrect limit is not its baseline plus the allowed rise")
    require(rule["abstention_floor"][0] == rule["baseline_correct_abstention"][0] - rule["abstention_max_fall"]
            and rule["abstention_floor"][1] == rule["baseline_correct_abstention"][1],
            "decision 26's abstention floor is not its baseline minus the allowed fall")
    require(rule["inconclusive_gains"] == list(range(1, rule["supported_min_gain"])),
            "decision 26's tiers leave a gap or overlap")
    require(set(rule["halt_reasons_against"]) | {"api_error"} == set(HALT_REASONS),
            "decision 26's halt reasons differ from the agent's")
    return rule


# --- inputs ----------------------------------------------------------------------------------

def load(run_id: str) -> dict:
    path = RESULTS_DIR / f"{run_id}.json"
    require(path.is_file(), f"no results/{run_id}.json")
    return json.loads(path.read_text(encoding="utf-8"))


def outcomes(judge: dict) -> dict[str, str]:
    return {i: outcome for outcome, ids in judge["ids_by_outcome"].items() for i in ids}


def check_inputs(rule: dict, base: dict, bjudge: dict, var: dict, vjudge: dict, tuning_agent: str | None) -> str:
    """The split both arms are on, once every input is checked."""
    v02 = hashlib.sha256(PROMPTS["v02"].encode("utf-8")).hexdigest()
    g = base["config"]["generation"]
    require(base["stage"] == "run" and g.get("model") == OPENAI_MODEL_ID and g.get("system_prompt_sha256") == v02,
            f"baseline {base['run_id']} is not a frozen v1.0 RAG run (v02 prompt, {OPENAI_MODEL_ID})")
    require(var["stage"] == "agent" and var["config"]["generation"].get("model") == OPENAI_MODEL_ID,
            f"variant {var['run_id']} is not an agent run on {OPENAI_MODEL_ID}")
    split = base["split"]
    require(split in ("tuning", "held_out") and var["split"] == split, "baseline and variant are on different splits")
    for judge, run in ((bjudge, base), (vjudge, var)):
        require(judge.get("stage") == "judge" and judge["source_run_id"] == run["run_id"],
                f"{judge['run_id']} did not judge {run['run_id']}")
        require(judge["split"] == split, f"{judge['run_id']} is not on the {split} split")
    require(all(bjudge["config"]["judge"].get(k) == vjudge["config"]["judge"].get(k) for k in JUDGE_IDENTITY_KEYS),
            "the two judge runs used different judges (model, temperature, response, prompt, or inputs)")
    require(base["errors"]["count"] == 0, f"baseline {base['run_id']} has generation errors")
    require(not var["errors"]["ids"],
            f"variant {var['run_id']} has api_error questions {var['errors']['ids']}. The only allowed remedy is "
            f"`eval run --regenerate-errors {var['run_id']}`, before any owner grading; never a full rerun.")
    for judge in (bjudge, vjudge):
        require(not judge["ids_by_outcome"].get("judge_error"),
                f"judge run {judge['run_id']} has judge errors on {judge['ids_by_outcome']['judge_error']}. "
                f"The only allowed remedy is `eval judge --resume {judge['run_id']}`.")
    require(not bjudge["ids_by_outcome"].get("generation_error"), "the baseline judge run has generation errors")
    require(set(outcomes(bjudge)) == set(outcomes(vjudge)), "the two arms cover different answerable questions")
    halted = {i for ids in var["halted"]["by_reason"].values() for i in ids}
    require(set(var["halted"]["by_reason"]) <= set(rule["halt_reasons_against"]),
            f"variant has unknown halt reasons {sorted(var['halted']['by_reason'])}")
    require(set(vjudge["ids_by_outcome"].get("generation_error", [])) <= halted,
            "the variant judge has generation errors that the variant run does not record as halted")
    if split == "held_out":
        require(tuning_agent is not None, "held-out mode needs --tuning-agent (the final tuning run) for sub-claims")
        stated = (len(bjudge["ids_by_outcome"]["correct"]), len(outcomes(bjudge)),
                  sorted(bjudge["ids_by_outcome"]["correct"]))
        require(stated == rule["baseline_correct"],
                "the baseline's judged-correct count and IDs do not match decision 26's stated baseline")
        incorrect = sorted(bjudge["ids_by_outcome"]["incorrect"])
        require((len(incorrect), len(outcomes(bjudge)), incorrect) == rule["baseline_incorrect"],
                "the baseline's judged-incorrect count and IDs do not match decision 26")
        ca = base["metrics"]["correct_abstention"]
        require((ca["count"], ca["n"]) == rule["baseline_correct_abstention"],
                "the baseline's correct abstentions do not match decision 26")
        require(var["metrics"]["correct_abstention"]["n"] == rule["abstention_floor"][1],
                "the variant's unanswerable count differs from decision 26's")
    return split


def prose_refusals(base: dict, var: dict) -> dict[str, list[str]]:
    """The owner's final prose-refusal review of both held-out runs: question IDs by arm."""
    directory = review_dir(var["run_id"])
    labels, key_map, manifest = (directory / n for n in ("labels.jsonl", "key_map.json", "manifest.json"))
    require(labels.is_file() and key_map.is_file() and manifest.is_file(),
            f"no final prose-refusal review for {var['run_id']}; run `eval prose-review` to completion")
    recorded = json.loads(manifest.read_text(encoding="utf-8"))
    require((recorded.get("rag_run_id"), recorded.get("agent_run_id")) == (base["run_id"], var["run_id"]),
            "the prose-refusal review names different runs")
    mapping = json.loads(key_map.read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in labels.read_text(encoding="utf-8").splitlines()]
    require(sorted(r["key"] for r in rows) == sorted(mapping), "the prose-refusal review does not cover every key")
    flagged: dict[str, list[str]] = {"rag": [], "agent": []}
    for r in rows:
        if r["prose_refusal"] is True:
            flagged[mapping[r["key"]]["arm"]].append(mapping[r["key"]]["id"])
    return {arm: sorted(ids) for arm, ids in flagged.items()}


# --- sub-claims ----------------------------------------------------------------------------------

def _source(path: str) -> str:
    try:
        return to_source_path(path)
    except UnmappedPathError:
        return path


def owner_check(run_id: str) -> tuple[dict[str, dict], bool]:
    """The owner-check rows (latest per ID) and whether grading is complete."""
    manifest = agent_grade.manifest_path(run_id)
    complete = manifest.is_file() and bool(json.loads(manifest.read_text(encoding="utf-8")).get("complete"))
    path = labels_path(run_id)
    rows = {}
    if path.is_file():
        for row in map(json.loads, path.read_text(encoding="utf-8").splitlines()):
            rows[row["id"]] = row
    return rows, complete


def subclaims(rule: dict, source_run: str, require_complete: bool) -> dict:
    source = load(source_run)
    require(source["stage"] == "agent" and source["split"] == "tuning",
            f"sub-claim run {source_run} is not an agent tuning run")
    path = REPORTS_DIR / source_run / "answers.jsonl"
    require(path.is_file(), f"no answers for {source_run} in reports/runs/")
    rows = {r["id"]: r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())}
    missing = sorted({*rule["subclaim_a"], rule["subclaim_b"]} - rows.keys())
    require(not missing, f"sub-claim run {source_run} has no answers for {missing}")
    labels, complete = owner_check(source_run)
    require(complete or not require_complete,
            f"the owner check on {source_run} is not complete; run `eval agent-grade --run {source_run}`")

    def owner_label(qid: str) -> str | None:
        if not complete:
            return None
        label = labels.get(qid, {}).get("owner_label")
        return label if label in LABELS else None

    def base(qid: str) -> dict:
        r = rows[qid]
        label = owner_label(qid)
        return {"state": r["state"], "halt_reason": r["halt_reason"], "owner_label": label,
                # No owner label (abstained, halted, or not yet graded) is not recovered (decision 26).
                "recovered": None if not complete else label == "correct"}

    table = {}
    for qid, deciding in sorted(rule["subclaim_a"].items()):
        r = rows[qid]
        table[qid] = {"claim": "a", "deciding_file": deciding, **base(qid),
                      "read_file_on_deciding_file": deciding in {_source(f) for f in r["files_read"]},
                      "grep_hit_in_deciding_file": deciding in {_source(f) for f in r["files_grep_hit"]},
                      "search_chunk_from_deciding_file": deciding in {_source(f) for f in r["files_search_hit"]}}
    b = rule["subclaim_b"]
    table[b] = {"claim": "b", "deciding_file": None, **base(b),
                "grep_called": rows[b]["tool_calls"].get("grep", 0) > 0,
                "grep_calls": rows[b]["tool_calls"].get("grep", 0)}
    return {"source_run_id": source_run, "owner_check_complete": complete,
            "label": "optimistic: these IDs come from tuning failures (decision 26)", "by_id": table}


def agreement(run_id: str, vjudge: dict) -> dict | None:
    """Judge-owner agreement on the owner-check sample, separately for the random sample and the additions."""
    labels, complete = owner_check(run_id)
    if not complete:
        return None
    judge = outcomes(vjudge)
    out = {}
    for part in ("random", "subclaim"):
        owner = {i: r["owner_label"] for i, r in labels.items() if r.get("part") == part}
        result = confusion(judge, owner)
        out[part] = {"agreement": proportion(result["agree"], result["n"]), "confusion_judge_by_owner":
                     result["matrix"], "disagreement_ids": result["disagreement_ids"]}
    return out


# --- the comparison ----------------------------------------------------------------------------

def _stats(values: list[float]) -> dict:
    values = sorted(values)
    return {"mean": statistics.mean(values) if values else None,
            "median": statistics.median(values) if values else None,
            "p90": values[int(0.9 * (len(values) - 1))] if values else None}


def _per(total: float | None, n: int) -> float | None:
    return None if total is None or n == 0 else round(total / n, 6)


def evaluate(rule: dict, split: str, base: dict, bjudge: dict, var: dict, vjudge: dict,
             prose: dict[str, list[str]] | None, tuning_agent: str | None) -> dict:
    answerable = set(outcomes(vjudge))
    halted_reason = {i: reason for reason, ids in var["halted"]["by_reason"].items() for i in ids}
    agent_out = {i: (f"halted:{halted_reason[i]}" if o == "generation_error" else o)
                 for i, o in outcomes(vjudge).items()}
    rag_out = outcomes(bjudge)
    flagged = prose or {"rag": [], "agent": []}
    agent_correct = {i for i in answerable if agent_out[i] == "correct" and i not in flagged["agent"]}
    rag_correct = {i for i in answerable if rag_out[i] == "correct" and i not in flagged["rag"]}
    rag_correct_stated = {i for i in answerable if rag_out[i] == "correct"}
    agent_incorrect = sorted(i for i in answerable if agent_out[i] == "incorrect")
    rag_incorrect = sorted(i for i in answerable if rag_out[i] == "incorrect")
    agent_ca, rag_ca = var["metrics"]["correct_abstention"], base["metrics"]["correct_abstention"]
    n = len(answerable)
    gain = len(agent_correct) - len(rag_correct)

    if split == "held_out":
        limit, floor = rule["incorrect_limit"][0], rule["abstention_floor"][0]
    else:  # information only: the same allowed changes, from the tuning baseline
        limit = len(rag_incorrect) + rule["incorrect_max_rise"]
        floor = rag_ca["count"] - rule["abstention_max_fall"]
    guards = {
        "incorrect": {"count": len(agent_incorrect), "n": n, "threshold": f"<= {limit}",
                      "passed": len(agent_incorrect) <= limit, "ids": agent_incorrect,
                      "rule": "judge label incorrect only; halted runs are not added (2026-12-18 amendment)"},
        "correct_abstention": {"count": agent_ca["count"], "n": agent_ca["n"], "threshold": f">= {floor}",
                               "passed": agent_ca["count"] >= floor,
                               "rule": "abstain() only; a halted run is not a correct abstention"},
    }
    guards_hold = all(g["passed"] for g in guards.values())
    if split != "held_out":
        verdict = "not applicable: decision 26's verdict is on the held-out split only"
    elif guards_hold and gain >= rule["supported_min_gain"]:
        verdict = "supported"
    elif guards_hold and gain in rule["inconclusive_gains"]:
        verdict = "inconclusive"
    else:
        verdict = "not supported"

    per_q = {q["id"]: q for q in var["per_question"]}
    agent_cost, rag_cost = var["usage"]["cost_usd"], base["usage"]["cost_usd"]
    agent_latency_total = sum(q["latency_s"] for q in var["per_question"])
    rag_mean = base["latency_s"]["mean"]
    rag_latency_total = None if rag_mean is None else rag_mean * base["n_questions"]
    regenerated = sorted({i for r in var.get("regenerations", []) for i in r["ids"]})
    tool_names = sorted({t for q in var["per_question"] for t in q["tool_calls"]})

    return {
        "split": split,
        "verdict": verdict,
        "gain": {"agent_correct": len(agent_correct), "rag_correct_recomputed": len(rag_correct),
                 "gain": gain, "tiers": {"supported": f">= {rule['supported_min_gain']} with both guards",
                                         "inconclusive": f"{rule['inconclusive_gains']} with both guards",
                                         "not_supported": "no gain, or a guard fails"}},
        "baseline": {"stated": {"correct": rule["baseline_correct"][0], "n": rule["baseline_correct"][1],
                                "ids": rule["baseline_correct"][2]} if split == "held_out" else None,
                     "computed_from_judge": {"correct": len(rag_correct_stated), "n": n,
                                             "ids": sorted(rag_correct_stated)},
                     "recomputed_under_prose_rule": {"correct": len(rag_correct), "n": n, "ids": sorted(rag_correct),
                                                     "prose_refusals_removed": sorted(rag_correct_stated - rag_correct)}},
        "guards": guards,
        "rates": {"agent_correct": proportion(len(agent_correct), n), "rag_correct": proportion(len(rag_correct), n),
                  "agent_incorrect": proportion(len(agent_incorrect), n),
                  "rag_incorrect": proportion(len(rag_incorrect), n),
                  "agent_correct_abstention": proportion(agent_ca["count"], agent_ca["n"]),
                  "rag_correct_abstention": proportion(rag_ca["count"], rag_ca["n"])},
        "paired": {"correct_agent_minus_rag": paired(agent_correct, rag_correct, answerable),
                   "incorrect_agent_minus_rag": paired(set(agent_incorrect), set(rag_incorrect), answerable)},
        "agent_outcomes_answerable": {o: sorted(i for i, v in agent_out.items() if v == o)
                                      for o in sorted(set(agent_out.values()))},
        "false_abstentions_and_prose_refusals": {
            "agent_false_abstention": sorted(var["ids"]["false_abstention"]),
            "rag_false_abstention": sorted(base["ids"]["false_abstention"]),
            "prose_refusals": ({"agent": flagged["agent"], "rag": flagged["rag"],
                                "agent_count": len(flagged["agent"]), "rag_count": len(flagged["rag"])}
                               if prose is not None else "not reviewed: the review covers held-out answers only"),
        },
        "halted": {"by_reason": var["halted"]["by_reason"],
                   "count": sum(len(ids) for ids in var["halted"]["by_reason"].values()),
                   "api_error_regenerated_ids": regenerated, "api_error_regenerated_count": len(regenerated)},
        "cost_usd": {"agent": {"total": agent_cost, "per_question": _per(agent_cost, var["n_questions"]),
                               "per_correct_answer": _per(agent_cost, len(agent_correct))},
                     "rag": {"total": rag_cost, "per_question": _per(rag_cost, base["n_questions"]),
                             "per_correct_answer": _per(rag_cost, len(rag_correct))}},
        "latency_s": {"agent": {**_stats([q["latency_s"] for q in var["per_question"]]),
                                "per_correct_answer": _per(agent_latency_total, len(agent_correct)),
                                "scope": var["latency_s"].get("scope")},
                      "rag": {"mean": rag_mean, "median": base["latency_s"]["median"], "p90": base["latency_s"]["p90"],
                              "per_correct_answer": _per(rag_latency_total, len(rag_correct)),
                              "scope": base["latency_s"].get("scope")}},
        "steps": {**_stats([q["steps"] for q in var["per_question"]]),
                  "by_question": {i: q["steps"] for i, q in sorted(per_q.items())}},
        "tool_choice": {"tools": tool_names,
                        "by_question": {i: {t: q["tool_calls"].get(t, 0) for t in tool_names}
                                        for i, q in sorted(per_q.items())},
                        "totals": {t: sum(q["tool_calls"].get(t, 0) for q in per_q.values()) for t in tool_names}},
        "citation_validity_ledger_verified": var["metrics"]["citation_validity"],
        "subclaims": subclaims(rule, tuning_agent if split == "held_out" else var["run_id"],
                               require_complete=split == "held_out"),
        "owner_agreement": agreement(var["run_id"], vjudge) if split == "tuning" else None,
        "noise_floor": rule["noise_floor"],
    }


def run_compare_agent(baseline: str, baseline_judge: str, variant: str, variant_judge: str,
                      tuning_agent: str | None = None) -> None:
    commit = require_clean_tree()
    try:
        rule = load_rule()
        base, bjudge, var, vjudge = (load(r) for r in (baseline, baseline_judge, variant, variant_judge))
        split = check_inputs(rule, base, bjudge, var, vjudge, tuning_agent)
        prose = prose_refusals(base, var) if split == "held_out" else None
        result = evaluate(rule, split, base, bjudge, var, vjudge, prose, tuning_agent)
    except NoReport as error:
        sys.exit(f"no report: {error}")
    run_id = new_run_id("compareagent")
    payload = {"run_id": run_id, "stage": "compareagent", "git_commit": commit,
               "inputs": {"baseline": baseline, "baseline_judge": baseline_judge, "variant": variant,
                          "variant_judge": variant_judge, "tuning_agent": tuning_agent},
               "rule": rule, **result}
    path = write_results(run_id, payload)
    print_report(payload)
    print(f"wrote {path}")


def _rate(metric: dict) -> str:
    lo, hi = metric["ci95"]
    return f"{metric['count']}/{metric['n']} [{lo:.2f}, {hi:.2f}]"


def print_report(p: dict) -> None:
    """Counts and question IDs only (L7)."""
    print(f"decision 26 ({p['split']}): agent {p['inputs']['variant']} vs RAG {p['inputs']['baseline']}")
    b = p["baseline"]
    if b["stated"]:
        print(f"  RAG baseline stated {b['stated']['correct']}/{b['stated']['n']}; recomputed under the prose rule "
              f"{b['recomputed_under_prose_rule']['correct']}/{b['recomputed_under_prose_rule']['n']} "
              f"(removed {b['recomputed_under_prose_rule']['prose_refusals_removed']})")
    r = p["rates"]
    print(f"  correct: agent {_rate(r['agent_correct'])}, RAG {_rate(r['rag_correct'])}; gain {p['gain']['gain']:+d}")
    d = p["paired"]["correct_agent_minus_rag"]
    print(f"  paired correct: {d['difference']['difference']:+.3f} [{d['difference']['ci95'][0]:.2f}, "
          f"{d['difference']['ci95'][1]:.2f}] agent only {d['first_only_ids']}, RAG only {d['second_only_ids']}")
    for name, g in p["guards"].items():
        extra = f" {g['ids']}" if g.get("ids") else ""
        print(f"  guard {name}: {g['count']}/{g['n']} (needs {g['threshold']}) {'PASS' if g['passed'] else 'FAIL'}{extra}")
    print(f"  agent outcomes (answerable): {p['agent_outcomes_answerable']}")
    print(f"  false abstentions and prose refusals: {p['false_abstentions_and_prose_refusals']}")
    print(f"  halted: {p['halted']['by_reason']}; api_error regenerated: {p['halted']['api_error_regenerated_ids']}")
    c, lat = p["cost_usd"], p["latency_s"]
    print(f"  cost per question: agent ${c['agent']['per_question']}, RAG ${c['rag']['per_question']}; per correct: "
          f"agent ${c['agent']['per_correct_answer']}, RAG ${c['rag']['per_correct_answer']}")
    print(f"  latency mean: agent {lat['agent']['mean']}s, RAG {lat['rag']['mean']}s; per correct: agent "
          f"{lat['agent']['per_correct_answer']}s, RAG {lat['rag']['per_correct_answer']}s")
    print(f"  steps: mean {p['steps']['mean']}, median {p['steps']['median']}, p90 {p['steps']['p90']}")
    tools = p["tool_choice"]["tools"]
    print("  tool choice: " + "  ".join(f"{t}" for t in tools))
    for qid, counts in p["tool_choice"]["by_question"].items():
        print(f"    {qid}: " + "  ".join(f"{counts[t]}" for t in tools))
    print(f"  sub-claims ({p['subclaims']['source_run_id']}, {p['subclaims']['label']}):")
    for qid, s in p["subclaims"]["by_id"].items():
        touched = (f"grep called {s['grep_called']} ({s['grep_calls']}x)" if s["claim"] == "b" else
                   f"read_file {s['read_file_on_deciding_file']}, grep hit {s['grep_hit_in_deciding_file']}, "
                   f"search chunk {s['search_chunk_from_deciding_file']}")
        print(f"    {qid} ({s['claim']}): {s['state']}; {touched}; owner {s['owner_label']}; recovered {s['recovered']}")
    if p["owner_agreement"]:
        for part, a in p["owner_agreement"].items():
            print(f"  owner agreement ({part}): {_rate(a['agreement'])}; disagreements {a['disagreement_ids']}")
    print(f"  noise floor: {p['noise_floor']}")
    print(f"VERDICT: {p['verdict']}")
