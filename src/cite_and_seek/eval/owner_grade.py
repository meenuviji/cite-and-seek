"""`cite-and-seek eval owner-grade`: blind owner grading of flipped answers (decision 24).

Grades every answerable question that abstained in the baseline run and was
answered, without error, in the variant run. The ID list is computed from the
two runs, never typed. The owner runs this in their own terminal: it prints
golden content (exception to L7, as in decision 15).

Blinding: this module reads only the two runs' answers and the golden set. It
never opens judge output, and it refuses to start once any judge run on the
variant exists, so the owner's labels are recorded before judge output exists.

No regrading: labels are appended to a partial file as they are entered and
the file is renamed to its final name when the last ID is labeled. A final
file means grading is closed; an interrupted session resumes at the first
unlabeled ID and never shows a labeled one again.
"""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from cite_and_seek.eval.golden import load_golden
from cite_and_seek.eval.runinfo import REPORTS_DIR, _git

KEYS = {"c": "correct", "p": "partial", "i": "incorrect"}


def grades_dir(variant_run: str) -> Path:
    return REPORTS_DIR.parent / "owner_grades" / variant_run


def read_answers(run_id: str) -> dict[str, dict]:
    path = REPORTS_DIR / run_id / "answers.jsonl"
    if not path.is_file():
        sys.exit(f"no answers for {run_id} in reports/runs/")
    return {r["id"]: r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())}


def flipped_ids(baseline: dict[str, dict], variant: dict[str, dict], answerable: set[str]) -> list[str]:
    """Answerable IDs that abstained in the baseline and were answered in the variant.

    A generation error on either side is neither an abstention nor an answer.
    """
    def abstained(row: dict) -> bool:
        return not row["error"] and bool(row.get("abstained"))

    def answered(row: dict) -> bool:
        return not row["error"] and not row.get("abstained")

    return sorted(i for i in answerable if abstained(baseline[i]) and answered(variant[i]))


def judge_exists(variant_run: str) -> bool:
    """True if any judge run, finished or not, has the variant as its source.

    Reads only judge_meta.json (source run, model, temperature, prompt hash), never labels.
    """
    for meta_path in REPORTS_DIR.glob("*/judge_meta.json"):
        if json.loads(meta_path.read_text(encoding="utf-8")).get("source_run_id") == variant_run:
            return True
    return False


def read_partial(path: Path, ids: list[str]) -> dict[str, str]:
    if not path.is_file():
        return {}
    done = {}
    for row in map(json.loads, path.read_text(encoding="utf-8").splitlines()):
        if row["id"] not in ids or row["owner_label"] not in KEYS.values() or row["id"] in done:
            sys.exit(f"{path} has an unexpected row for {row['id']}; refusing to continue")
        done[row["id"]] = row["owner_label"]
    return done


def ask_label() -> str | None:
    """A label, or None to quit. There is no skip: every flipped question is graded."""
    while True:
        key = input("label [c/p/i, q to quit]: ").strip().lower()
        if key == "q":
            return None
        if key in KEYS:
            return KEYS[key]


def run_owner_grade(variant_run: str, baseline_run: str) -> None:
    out_dir = grades_dir(variant_run)
    final_path = out_dir / "owner_labels.jsonl"
    partial_path = out_dir / "owner_labels.partial.jsonl"
    manifest_path = out_dir / "manifest.json"
    if final_path.exists():
        sys.exit(f"owner labels for {variant_run} are final ({final_path}); regrading is not allowed")
    if judge_exists(variant_run):
        sys.exit(f"a judge run on {variant_run} already exists; owner grading must come first "
                 "(decision 24)")

    baseline, variant = read_answers(baseline_run), read_answers(variant_run)
    golden = {q.id: q for q in load_golden()}
    if baseline.keys() != golden.keys() or variant.keys() != golden.keys():
        sys.exit("baseline and variant runs must both cover exactly the tuning split")
    ids = flipped_ids(baseline, variant, {i for i, q in golden.items() if q.answerable})

    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"variant_run_id": variant_run, "baseline_run_id": baseline_run, "ids": ids,
                "rule": "answerable; abstained in baseline; answered without error in variant"}
    if manifest_path.is_file():
        recorded = json.loads(manifest_path.read_text(encoding="utf-8"))
        if {k: recorded.get(k) for k in manifest} != manifest:
            sys.exit(f"{manifest_path} does not match these runs; refusing to continue")
    else:
        manifest_path.write_text(json.dumps(
            {**manifest, "git_commit": _git("rev-parse", "HEAD"),
             "started_utc": datetime.now(UTC).isoformat(timespec="seconds")}, indent=2) + "\n",
            encoding="utf-8")

    done = read_partial(partial_path, ids)
    print(f"owner grading of {variant_run} against {baseline_run}: {len(ids)} flipped IDs {ids}; "
          f"{len(done)} already labeled.")
    print("Keys: c correct, p partial, i incorrect, q quit (progress is saved; no skip).\n")
    with partial_path.open("a", encoding="utf-8") as handle:
        for n, qid in enumerate(ids, start=1):
            if qid in done:
                continue
            q = golden[qid]
            facts = "\n".join(f"  - {f}" for f in q.expected_facts) or "  - (none listed)"
            print(f"===== [{n}/{len(ids)}] {qid} =====")
            print(f"QUESTION:\n{q.question}\n\nREFERENCE ANSWER:\n{q.ground_truth_answer}\n")
            print(f"EXPECTED FACTS:\n{facts}\n\nCANDIDATE ANSWER:\n{variant[qid]['text']}\n")
            label = ask_label()
            if label is None:
                break
            done[qid] = label
            handle.write(json.dumps({"id": qid, "owner_label": label}) + "\n")
            handle.flush()
            print()
    if len(done) == len(ids):
        partial_path.rename(final_path)
        print(f"all {len(ids)} labeled; final labels in {final_path}")
    else:
        print(f"{len(done)}/{len(ids)} labeled; rerun the same command to continue")
