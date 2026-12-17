"""`cite-and-seek eval decision24`: apply decision 24's keep rule to finished runs.

Reads only committed aggregates and IDs in results/ (L15), the owner's final
labels (IDs and labels only), and decision 24's own text in docs/decisions.md,
from which the thresholds, baselines, official run ID, and target subset are
parsed at run time. Never reads answers, judge reasons, or the golden set.
Terminal output and the results file hold counts and question IDs only (L7).

It refuses to decide ("no decision") unless every input is what decision 24
requires: the official baseline, a v03-relaxed variant and a v02 noise rerun
whose configurations differ from the baseline only in the prompt, the same
judge for both judge runs, the owner's final labels on exactly the flipped IDs,
and no generation or unlabeled judge errors.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

from cite_and_seek.eval import REPO_ROOT
from cite_and_seek.eval.judge import LABELS
from cite_and_seek.eval.owner_grade import grades_dir
from cite_and_seek.eval.runinfo import RESULTS_DIR, new_run_id, require_clean_tree, write_results
from cite_and_seek.eval.stats import newcombe_paired, proportion
from cite_and_seek.generation import PROMPTS

DECISIONS_PATH = REPO_ROOT / "docs" / "decisions.md"
SECTION_HEADING = "## 24. v0.3 preregistration: abstention-prompt experiment"
# Every line of decision 24 this report parses (the Single variable, Primary metric, and Guard
# metrics lines and the Keep rule block), exactly as committed in 148cb17. Any edit stops the report.
PINNED_TEXT_SHA256 = "7fcee8542381bba4daaa96b88190927ecf773b2b206632060c76b76ebb95adb0"
PINNED_LINES = (r"^\*\*Single variable:\*\*.*$", r"^\*\*Primary metric:\*\*.*$", r"^\*\*Guard metrics\*\*.*$")
# Configuration keys that may differ between the baseline and the variant or noise run.
ALLOWED_CONFIG_DIFFERENCES = ("git_commit", "git_dirty", "machine.", "generation.preflight.",
                              "generation.system_prompt_name", "generation.system_prompt_sha256",
                              "purpose")
JUDGE_IDENTITY_KEYS = ("model", "temperature", "response", "system_prompt_sha256", "inputs")

PATTERNS = {
    "official_run": r"identical to the official v0\.2 run `([^`]+)`",
    "primary": r"^\*\*Primary metric:\*\* False abstentions on the 36 answerable tuning questions\. "
               r"Baseline (\d+)/(\d+) \(([^)]*)\)\. Target subset, the false abstentions with a correct "
               r"file in the top 5: ([^.]+)\.$",
    "guard": r"^\*\*Guard metrics\*\* \(baselines from `results/v0\.2-summary\.md`\): judged incorrect on "
             r"answerable, (\d+)/(\d+) \(([^)]*)\); correct abstentions on unanswerable, (\d+)/(\d+); "
             r"abstention-format violations, (\d+)/(\d+); answers with an invalid citation, (\d+)/(\d+); "
             r"answers with no citation, (\d+)/(\d+)\.$",
    "rule1": r"^1\. False abstentions are (\d+)/(\d+) or fewer\.$",
    "rule2": r"^2\. Judged incorrect is (\d+)/(\d+) or fewer \(a rise of at most 1\), using owner labels "
             r"where the owner check applies\.$",
    "rule3": r"^3\. Correct abstentions on unanswerable are (\d+)/(\d+) or more \(a fall of at most 1\)\.$",
    "rule4": r"^4\. At most (\d+) question has an abstention-format violation, an invalid citation, or no "
             r"citation \(baseline 0 for each\)\.$",
}


class NoDecision(RuntimeError):
    """An input is not what decision 24 requires; the keep rule is not applied."""


def ids(text: str) -> list[str]:
    return sorted(part.strip() for part in text.split(","))


def load_rule(path: Path = DECISIONS_PATH) -> dict:
    """Thresholds, baselines, official run, and target subset, parsed from decision 24's text."""
    text = path.read_text(encoding="utf-8")
    if text.count(SECTION_HEADING) != 1:
        raise NoDecision(f"decision 24 heading not found exactly once in {path.name}")
    section = text[text.index(SECTION_HEADING):]
    nxt = section.find("\n## ", len(SECTION_HEADING))
    section = section if nxt < 0 else section[:nxt]
    start = section.find("**Keep rule**")
    end = section.find("Otherwise the v0.2 prompt stays.")
    if start < 0 or end < 0:
        raise NoDecision("decision 24 keep rule text is missing")
    block = section[start:end + len("Otherwise the v0.2 prompt stays.")]
    pinned = []
    for pattern in PINNED_LINES:
        lines = re.findall(pattern, section, flags=re.MULTILINE)
        if len(lines) != 1:
            raise NoDecision("decision 24 text is missing a line this report parses")
        pinned.append(lines[0])
    if hashlib.sha256("\n".join([*pinned, block]).encode("utf-8")).hexdigest() != PINNED_TEXT_SHA256:
        raise NoDecision("decision 24 text has changed since it was preregistered")
    found = {}
    for name, pattern in PATTERNS.items():
        matches = re.findall(pattern, section, flags=re.MULTILINE)
        if len(matches) != 1:
            raise NoDecision(f"decision 24 text for {name} is missing or changed")
        found[name] = matches[0]
    p, g = found["primary"], found["guard"]
    return {
        "official_run": found["official_run"],
        "target_subset": ids(p[3]),
        "baseline": {"false_abstention": (int(p[0]), int(p[1]), ids(p[2])),
                     "judged_incorrect": (int(g[0]), int(g[1]), ids(g[2])),
                     "correct_abstention": (int(g[3]), int(g[4])),
                     "format_violation": (int(g[5]), int(g[6])),
                     "invalid_citation": (int(g[7]), int(g[8])),
                     "without_citations": (int(g[9]), int(g[10]))},
        "max_false_abstention": tuple(map(int, found["rule1"])),
        "max_judged_incorrect": tuple(map(int, found["rule2"])),
        "min_correct_abstention": tuple(map(int, found["rule3"])),
        "max_rule_violation_questions": int(found["rule4"]),
        "pinned_text_sha256": PINNED_TEXT_SHA256,
    }


def flatten(config: dict, prefix: str = "") -> dict:
    out = {}
    for key, value in config.items():
        if isinstance(value, dict):
            out.update(flatten(value, f"{prefix}{key}."))
        else:
            out[f"{prefix}{key}"] = value
    return out


def config_differences(baseline: dict, other: dict) -> list[str]:
    a, b = flatten(baseline["config"]), flatten(other["config"])
    return sorted(k for k in a.keys() | b.keys()
                  if a.get(k) != b.get(k) and not any(k == p or (p.endswith(".") and k.startswith(p))
                                                       for p in ALLOWED_CONFIG_DIFFERENCES))


def prompt_sha(run: dict) -> str:
    return run["config"]["generation"]["system_prompt_sha256"]


def prompt_name(run: dict) -> str:
    return run["config"]["generation"].get("system_prompt_name", "v02")  # baseline predates the field


def require(condition: bool, message: str) -> None:
    if not condition:
        raise NoDecision(message)


def check_inputs(rule, baseline, base_judge, variant, var_judge, noise, labels, manifest) -> None:
    v02_sha = hashlib.sha256(PROMPTS["v02"].encode("utf-8")).hexdigest()
    relaxed_sha = hashlib.sha256(PROMPTS["v03-relaxed"].encode("utf-8")).hexdigest()
    require(baseline["run_id"] == rule["official_run"],
            f"baseline {baseline['run_id']} is not decision 24's official run {rule['official_run']}")
    require(baseline["stage"] == "run" and prompt_sha(baseline) == v02_sha, "baseline is not a v02 RAG run")
    require(variant["stage"] == "relaxed" and prompt_name(variant) == "v03-relaxed"
            and prompt_sha(variant) == relaxed_sha, "variant is not a v03-relaxed run")
    require(noise["stage"] == "noise" and prompt_sha(noise) == v02_sha
            and noise["config"].get("purpose") == "noise_control", "noise run is not a v02 noise-control rerun")
    for run in (baseline, variant, noise):
        require(run["split"] == "tuning", f"{run['run_id']} is not on the tuning split")
        require(run["n_questions"] == baseline["n_questions"], f"{run['run_id']} covers a different set")
        # Decision 24 denominators assume every question was answered.
        require(run["errors"]["count"] == 0,
                f"no decision: {run['run_id']} has generation errors on {run['errors']['ids']}. "
                "The only allowed remedy is regenerating these question IDs alone, with identical "
                "configuration, before owner grading; never a full rerun.")
    for run in (variant, noise):
        diffs = config_differences(baseline, run)
        require(not diffs, f"{run['run_id']} differs from the baseline in more than the prompt: {diffs}")
    for judge, run in ((base_judge, baseline), (var_judge, variant)):
        require(judge["source_run_id"] == run["run_id"], f"{judge['run_id']} did not judge {run['run_id']}")
        require(judge["split"] == "tuning", f"{judge['run_id']} is not on the tuning split")
    same_judge = all(base_judge["config"]["judge"].get(k) == var_judge["config"]["judge"].get(k)
                     for k in JUDGE_IDENTITY_KEYS)
    require(same_judge, "the two judge runs used different judges (model, temperature, or prompt)")
    require(baseline_numbers(baseline, base_judge) == rule["baseline"],
            "the baseline's computed numbers do not match decision 24's stated baselines")
    require(not base_judge["ids_by_outcome"]["judge_error"], "the baseline judge run has judge errors")
    flips = flipped(baseline, variant, answerable_ids(var_judge))
    require((manifest.get("baseline_run_id"), manifest.get("variant_run_id")) ==
            (baseline["run_id"], variant["run_id"]), "owner-grade manifest names different runs")
    require(sorted(manifest.get("ids", [])) == flips and sorted(labels) == flips,
            f"owner labels do not cover exactly the flipped IDs {flips}")
    unlabeled = sorted(set(var_judge["ids_by_outcome"]["judge_error"]) - set(labels))
    require(not unlabeled,
            f"no decision: judge run {var_judge['run_id']} has judge errors on {unlabeled}, which have "
            "no owner label. The only allowed remedy is re-judging these answers alone with "
            f"`eval judge --resume {var_judge['run_id']}`.")


def answerable_ids(judge: dict) -> set[str]:
    return {i for group in judge["ids_by_outcome"].values() for i in group}


def flipped(baseline: dict, variant: dict, answerable: set[str]) -> list[str]:
    """Abstained in the baseline, answered in the variant (neither run has errors here)."""
    return sorted(set(baseline["ids"]["false_abstention"]) & (answerable - set(variant["ids"]["false_abstention"])))


def baseline_numbers(run: dict, judge: dict) -> dict:
    m = run["metrics"]
    incorrect = judge["ids_by_outcome"]["incorrect"]
    return {"false_abstention": (m["false_abstention"]["count"], m["false_abstention"]["n"],
                                 sorted(run["ids"]["false_abstention"])),
            "judged_incorrect": (len(incorrect), judge["n_answerable"], sorted(incorrect)),
            "correct_abstention": (m["correct_abstention"]["count"], m["correct_abstention"]["n"]),
            "format_violation": (m["abstention_format_violation"]["count"], m["abstention_format_violation"]["n"]),
            "invalid_citation": (m["answers_with_invalid_citation"]["count"],
                                 m["answers_with_invalid_citation"]["n"]),
            "without_citations": (m["answers_without_citations"]["count"], m["answers_without_citations"]["n"])}


def final_labels(judge: dict, owner: dict[str, str]) -> dict[str, str]:
    """Judge outcome per answerable ID, with the owner's label replacing it on every flipped ID."""
    labels = {i: outcome for outcome, group in judge["ids_by_outcome"].items() for i in group}
    labels.update(owner)
    return labels


def rule_violation_ids(run: dict) -> list[str]:
    return sorted(set(run["ids"]["format_violation"]) | set(run["ids"]["invalid_citation"])
                  | set(run["ids"]["without_citations"]))


def paired(first: set[str], second: set[str], universe: set[str]) -> dict:
    both, only_first, only_second = len(first & second), len(first - second), len(second - first)
    return {"first_only_ids": sorted(first - second), "second_only_ids": sorted(second - first),
            "difference": newcombe_paired(both, only_first, only_second,
                                          len(universe) - both - only_first - only_second)}


def evaluate(rule, baseline, base_judge, variant, var_judge, noise, labels) -> dict:
    answerable = answerable_ids(var_judge)
    unanswerable_n = variant["metrics"]["correct_abstention"]["n"]
    var_final = final_labels(var_judge, labels)
    base_final = final_labels(base_judge, {})
    var_fa = set(variant["ids"]["false_abstention"])
    base_fa = set(baseline["ids"]["false_abstention"])
    incorrect = sorted(i for i in answerable if var_final[i] == "incorrect")
    correct_abst = variant["metrics"]["correct_abstention"]["count"]
    violations = rule_violation_ids(variant)

    fa_max, fa_n = rule["max_false_abstention"]
    inc_max, inc_n = rule["max_judged_incorrect"]
    ca_min, ca_n = rule["min_correct_abstention"]
    require(len(answerable) == fa_n == inc_n and unanswerable_n == ca_n,
            f"denominators {len(answerable)}/{unanswerable_n} differ from decision 24's {fa_n}/{ca_n}")
    conditions = {
        "1_false_abstention": {"count": len(var_fa), "n": fa_n, "threshold": f"<= {fa_max}",
                               "passed": len(var_fa) <= fa_max},
        "2_judged_incorrect": {"count": len(incorrect), "n": inc_n, "threshold": f"<= {inc_max}",
                               "passed": len(incorrect) <= inc_max, "ids": incorrect},
        "3_correct_abstention": {"count": correct_abst, "n": ca_n, "threshold": f">= {ca_min}",
                                 "passed": correct_abst >= ca_min},
        "4_rule_violation_questions": {"count": len(violations), "threshold":
                                       f"<= {rule['max_rule_violation_questions']}",
                                       "passed": len(violations) <= rule["max_rule_violation_questions"],
                                       "ids": violations},
    }
    keep = all(c["passed"] for c in conditions.values())
    var_correct = {i for i in answerable if var_final[i] == "correct"}
    base_correct = {i for i in answerable if base_final[i] == "correct"}
    target = {}
    for i in rule["target_subset"]:
        outcome = "abstained" if i in var_fa else var_final.get(i, "missing")
        target.setdefault(outcome, []).append(i)
    noise_flips = {
        "abstained_only_in_noise": sorted(set(noise["ids"]["false_abstention"]) - base_fa),
        "abstained_only_in_official": sorted(base_fa - set(noise["ids"]["false_abstention"])),
        "missed_abstention_changed": sorted(set(noise["ids"]["missed_abstention"])
                                            ^ set(baseline["ids"]["missed_abstention"])),
        **{f"{key}_changed": sorted(set(noise["ids"][key]) ^ set(baseline["ids"][key]))
           for key in ("format_violation", "invalid_citation", "without_citations")},
    }
    return {
        "verdict": "keep v03-relaxed" if keep else "v0.2 prompt stays",
        "conditions": conditions,
        "owner_labeled_ids": sorted(labels),
        "rates": {"variant_false_abstention": proportion(len(var_fa), fa_n),
                  "variant_judged_incorrect": proportion(len(incorrect), inc_n),
                  "variant_correct": proportion(len(var_correct), inc_n),
                  "baseline_correct": proportion(len(base_correct), inc_n),
                  "variant_correct_abstention": proportion(correct_abst, ca_n)},
        "paired": {"false_abstention_variant_minus_baseline": paired(var_fa, base_fa, answerable),
                   "correct_variant_minus_baseline": paired(var_correct, base_correct, answerable)},
        "target_subset_by_outcome": {k: sorted(v) for k, v in target.items()},
        "noise_control": {"run_id": noise["run_id"], "rule_based_flips_vs_official": noise_flips,
                          "judged": False, "part_of_keep_rule": False},
    }


def load(run_id: str) -> dict:
    path = RESULTS_DIR / f"{run_id}.json"
    if not path.is_file():
        raise NoDecision(f"no results/{run_id}.json")
    return json.loads(path.read_text(encoding="utf-8"))


def load_owner(variant_run: str) -> tuple[dict[str, str], dict]:
    directory = grades_dir(variant_run)
    final, manifest = directory / "owner_labels.jsonl", directory / "manifest.json"
    if not final.is_file() or not manifest.is_file():
        raise NoDecision(f"no final owner labels for {variant_run}; run `eval owner-grade` to completion")
    labels = {r["id"]: r["owner_label"] for r in map(json.loads, final.read_text(encoding="utf-8").splitlines())}
    if any(label not in LABELS for label in labels.values()):
        raise NoDecision("owner labels contain an unknown label")
    return labels, json.loads(manifest.read_text(encoding="utf-8"))


def run_decision24(baseline_run: str, baseline_judge: str, variant_run: str, variant_judge: str,
                   noise_run: str) -> None:
    commit = require_clean_tree()
    try:
        rule = load_rule()
        runs = [load(r) for r in (baseline_run, baseline_judge, variant_run, variant_judge, noise_run)]
        labels, manifest = load_owner(variant_run)
        check_inputs(rule, *runs, labels, manifest)
        result = evaluate(rule, *runs, labels)
    except NoDecision as error:
        sys.exit(f"no decision: {error}" if not str(error).startswith("no decision") else str(error))
    run_id = new_run_id("decision24")
    payload = {"run_id": run_id, "stage": "decision24", "git_commit": commit,
               "inputs": {"baseline": baseline_run, "baseline_judge": baseline_judge, "variant": variant_run,
                          "variant_judge": variant_judge, "noise": noise_run},
               "rule": {k: v for k, v in rule.items() if k != "baseline"}, "baseline_stated": rule["baseline"],
               **result}
    path = write_results(run_id, payload)
    print_report(payload)
    print(f"wrote {path}")


def print_report(payload: dict) -> None:
    """Counts and question IDs only (L7)."""
    print(f"decision 24 on variant {payload['inputs']['variant']} vs {payload['inputs']['baseline']}")
    for name, c in payload["conditions"].items():
        n = f"/{c['n']}" if "n" in c else ""
        extra = f" {c['ids']}" if c.get("ids") else ""
        print(f"  {name}: {c['count']}{n} (needs {c['threshold']}) {'PASS' if c['passed'] else 'FAIL'}{extra}")
    for name, p in payload["paired"].items():
        d = p["difference"]
        print(f"  {name}: {d['difference']:+.3f} [{d['ci95'][0]:.2f}, {d['ci95'][1]:.2f}] "
              f"variant only {p['first_only_ids']}, baseline only {p['second_only_ids']}")
    print(f"  target subset by outcome: {payload['target_subset_by_outcome']}")
    print(f"  noise control (not judged, not decisive): {payload['noise_control']['rule_based_flips_vs_official']}")
    print(f"VERDICT: {payload['verdict']}")
