"""`cite-and-seek eval agent-grade`: decision 26's owner check on an agent tuning run.

Sample, as decision 26 states it (parsed from its text at run time, refusing if that text changes):
the eligible answers are the answerable tuning questions whose agent run ended in a validated answer;
their IDs are sorted, shuffled with `random.Random(2026)` (the decision 15 method, `calibrate.sample_order`),
and graded in that order until 15 are labelled, a skipped answer being recorded and the next one shown.
Then any of the sub-claim IDs that ended in a validated answer and has no owner label yet is added and
graded, with no skip, because the sub-claim table needs its label.

Blinding: this module reads only the run's answers, its results file (state and api_error IDs), and the
golden set. It never opens judge output, and it refuses to start once any judge run on the run exists,
so the sample is drawn and graded before any judge output on that run exists.

Labels go to reports/calibration/<run_id>/owner_labels.jsonl in the calibration format, so
`eval calibrate score --judge-run <id>` reports agreement unchanged; each row also says whether it is part
of the random sample or a sub-claim addition. The manifest beside it records the order and, once grading
is complete, the two ID lists; a complete manifest closes grading. The owner runs this in their own
terminal: it prints golden content (the L7 exception, as in decisions 15 and 24).
"""

import hashlib
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

from cite_and_seek.eval import REPO_ROOT
from cite_and_seek.eval.calibrate import eligible_rows, labels_path, sample_order
from cite_and_seek.eval.golden import load_golden
from cite_and_seek.eval.owner_grade import judge_exists
from cite_and_seek.eval.runinfo import RESULTS_DIR, _git

DECISIONS_PATH = REPO_ROOT / "docs" / "decisions.md"
SECTION_HEADING = "## 26. v2.0 preregistration: agent vs frozen RAG v1.0"
# Decision 26's owner-check block (from "**Owner check:**" through the Blinding line), as committed.
PINNED_OWNER_CHECK_SHA256 = "0ea5aafcc20ca06794dd4ec1316ecd7460f3fb97c22977cf28b0f44e7d3c9eff"
KEYS = {"c": "correct", "p": "partial", "i": "incorrect", "s": "skipped"}


class RuleError(RuntimeError):
    """Decision 26's owner-check text is missing or changed."""


def decision26_section(path: Path | None = None) -> str:
    path = path or DECISIONS_PATH  # looked up at call time
    text = path.read_text(encoding="utf-8")
    if text.count(SECTION_HEADING) != 1:
        raise RuleError(f"decision 26 heading not found exactly once in {path.name}")
    section = text[text.index(SECTION_HEADING):]
    nxt = section.find("\n## ", len(SECTION_HEADING))
    return section if nxt < 0 else section[:nxt]


def owner_check_block(section: str) -> str:
    match = re.search(r"^\*\*Owner check:\*\*.*?^- \*\*Blinding:\*\*[^\n]*$", section, flags=re.MULTILINE | re.DOTALL)
    if match is None:
        raise RuleError("decision 26 owner-check text is missing")
    return match.group(0)


def load_sample_rule(path: Path | None = None) -> dict:
    """Seed, target, and sub-claim IDs, parsed from decision 26's owner-check text."""
    block = owner_check_block(decision26_section(path))
    if hashlib.sha256(block.encode("utf-8")).hexdigest() != PINNED_OWNER_CHECK_SHA256:
        raise RuleError("decision 26 owner-check text has changed since it was preregistered")
    seed = re.findall(r"shuffled with `random\.Random\((\d+)\)`", block)
    target = re.findall(r"^  - The owner grades in that order until (\d+) are labelled\.$", block, flags=re.MULTILINE)
    subclaims = re.findall(r"^- \*\*Sub-claim IDs:\*\* added to the sample are any of ((?:Q\d+, )+)and (Q\d+) "
                           r"that ended in a validated answer and are not already in it\.$", block, flags=re.MULTILINE)
    if len(seed) != 1 or len(target) != 1 or len(subclaims) != 1:
        raise RuleError("decision 26 owner-check text for the seed, target, or sub-claim IDs is missing")
    listed, last = subclaims[0]
    return {"seed": int(seed[0]), "target": int(target[0]),
            "subclaim_ids": [*(i.strip() for i in listed.split(",") if i.strip()), last],
            "pinned_text_sha256": PINNED_OWNER_CHECK_SHA256}


def manifest_path(run_id: str) -> Path:
    return labels_path(run_id).parent / "manifest.json"


def read_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []


def ask_label(allow_skip: bool) -> str | None:
    """A label, "skipped" (only where allowed), or None to quit."""
    prompt = "label [c/p/i/s, q to quit]: " if allow_skip else "label [c/p/i, q to quit; no skip]: "
    while True:
        key = input(prompt).strip().lower()
        if key == "q":
            return None
        if key in KEYS and (allow_skip or key != "s"):
            return KEYS[key]


def show(q, answer: str, header: str) -> None:
    facts = "\n".join(f"  - {f}" for f in q.expected_facts) or "  - (none listed)"
    print(f"===== {header} {q.id} =====")
    print(f"QUESTION:\n{q.question}\n\nREFERENCE ANSWER:\n{q.ground_truth_answer}\n")
    print(f"EXPECTED FACTS:\n{facts}\n\nCANDIDATE ANSWER:\n{answer}\n")


def run_agent_grade(run_id: str) -> None:
    try:
        rule = load_sample_rule()
    except RuleError as error:
        sys.exit(f"refusing to grade: {error}")
    result_path = RESULTS_DIR / f"{run_id}.json"
    if not result_path.is_file():
        sys.exit(f"refusing to grade: no results/{run_id}.json")
    payload = json.loads(result_path.read_text(encoding="utf-8"))
    if payload.get("stage") != "agent" or payload.get("split") != "tuning":
        sys.exit(f"refusing to grade: {run_id} is not an agent tuning run (decision 26 samples the tuning run)")
    if payload["errors"]["ids"]:
        sys.exit(f"refusing to grade: {run_id} has api_error questions {payload['errors']['ids']}; regenerate "
                 f"them first (`eval run --regenerate-errors {run_id}`), which grading would then block")
    if judge_exists(run_id):
        sys.exit(f"refusing to grade: a judge run on {run_id} already exists; owner grading must come first "
                 "(decision 26)")

    rows = eligible_rows(run_id)  # answerable, no error (no halt), not abstained: validated answers
    golden = {q.id: q for q in load_golden()}
    order = sample_order(list(rows), seed=rule["seed"])
    eligible_subclaims = [i for i in rule["subclaim_ids"] if i in rows]
    path, mpath = labels_path(run_id), manifest_path(run_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest = {"run_id": run_id, "seed": rule["seed"], "target": rule["target"], "order": order,
                "subclaim_ids": rule["subclaim_ids"], "eligible_subclaim_ids": eligible_subclaims,
                "pinned_text_sha256": rule["pinned_text_sha256"],
                "rule": "answerable tuning questions ending in a validated answer; sorted, then shuffled with the "
                        "seed; graded in order until target labelled (skip allowed); then eligible sub-claim "
                        "IDs without an owner label (no skip)"}
    if mpath.is_file():
        recorded = json.loads(mpath.read_text(encoding="utf-8"))
        if recorded.get("complete"):
            sys.exit(f"owner grading of {run_id} is complete ({mpath}); regrading is not allowed")
        if {k: recorded.get(k) for k in manifest} != manifest:
            sys.exit(f"{mpath} does not match this run and decision 26; refusing to continue")
        started = {k: recorded[k] for k in ("git_commit", "started_utc")}
    else:
        started = {"git_commit": _git("rev-parse", "HEAD"),
                   "started_utc": datetime.now(UTC).isoformat(timespec="seconds")}
        mpath.write_text(json.dumps({**manifest, **started}, indent=2) + "\n", encoding="utf-8")

    done: dict[str, dict] = {}  # the latest row per ID
    for row in read_rows(path):
        if row["id"] not in rows or row["owner_label"] not in KEYS.values():
            sys.exit(f"{path} has an unexpected row for {row['id']}; refusing to continue")
        done[row["id"]] = row

    def labelled(part: str) -> list[str]:
        return [i for i, r in done.items() if r["part"] == part and r["owner_label"] != "skipped"]

    print(f"owner check on {run_id}: {len(order)} validated answers, target {rule['target']} labels, "
          f"then sub-claim additions from {eligible_subclaims}.")
    print("Keys: c correct, p partial, i incorrect, s skip (random sample only), q quit (progress is saved).\n")
    with path.open("a", encoding="utf-8") as handle:
        def record(qid: str, label: str, part: str) -> None:
            done[qid] = {"id": qid, "owner_label": label, "part": part}
            handle.write(json.dumps(done[qid]) + "\n")
            handle.flush()
            print()

        for qid in order:  # the random sample
            if len(labelled("random")) >= rule["target"]:
                break
            if qid in done:
                continue
            show(golden[qid], rows[qid]["text"], f"[{len(labelled('random')) + 1}/{rule['target']}]")
            label = ask_label(allow_skip=True)
            if label is None:
                return print(f"{len(labelled('random'))}/{rule['target']} labelled; rerun to continue")
            record(qid, label, "random")

        additions = [i for i in eligible_subclaims
                     if not (i in done and done[i]["owner_label"] != "skipped")]
        for n, qid in enumerate(additions, start=1):
            show(golden[qid], rows[qid]["text"], f"[sub-claim addition {n}/{len(additions)}]")
            label = ask_label(allow_skip=False)
            if label is None:
                return print(f"sub-claim additions {n - 1}/{len(additions)} labelled; rerun to continue")
            record(qid, label, "subclaim")

    final = {**manifest, **started, "complete": True,
             "completed_utc": datetime.now(UTC).isoformat(timespec="seconds"),
             "random_sample_ids": sorted(labelled("random")), "subclaim_addition_ids": sorted(labelled("subclaim"))}
    mpath.write_text(json.dumps(final, indent=2) + "\n", encoding="utf-8")
    print(f"complete: {len(final['random_sample_ids'])} in the random sample, sub-claim additions "
          f"{final['subclaim_addition_ids']}; labels in {path}")
