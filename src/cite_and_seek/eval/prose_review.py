"""`cite-and-seek eval prose-review`: the owner's prose-refusal review (decision 26; agent contract section 9).

A prose refusal is an answer (not an abstention) whose text says the evidence is insufficient. It is never
correct in either arm, and on an unanswerable question it is not a correct abstention (decision 26 and its
2026-12-18 amendment). The owner identifies them by the same rule for both arms, after the freeze, on the
held-out answers of both arms shuffled together without arm labels, before seeing the agent arm's judge
output, in their own terminal (the L7 exception).

Items: every answered row (no error, not abstained) of the frozen RAG v1.0 held-out run and of the agent's
held-out run. Their (arm, id) pairs are sorted, shuffled with `random.Random(SEED)`, and given opaque keys
(P01, P02, ...). The display shows the key, the question, and the answer text only: never the arm, a run
ID, the reference answer, or a judge label. Both arms' texts cite source_path form (contract section 6).

Files, under reports/prose_review/<agent_run_id>/:
- manifest.json: the two runs, the seed, the keys in display order, the commit and start time;
- key_map.json: key -> arm, run, question ID; written once and never shown during the review;
- labels.partial.jsonl, renamed to labels.jsonl when every key is labelled: key and yes/no only.
A final labels.jsonl closes the review. It refuses to start once any judge run on the agent run exists.
"""

import json
import random
import sys
from datetime import UTC, datetime
from pathlib import Path

from cite_and_seek.eval.golden import load_golden
from cite_and_seek.eval.owner_grade import judge_exists, read_answers
from cite_and_seek.eval.runinfo import REPORTS_DIR, RESULTS_DIR, _git

SEED = 2026
KEYS = {"y": True, "n": False}


def review_dir(agent_run: str) -> Path:
    return REPORTS_DIR.parent / "prose_review" / agent_run


def load_results(run_id: str) -> dict:
    path = RESULTS_DIR / f"{run_id}.json"
    if not path.is_file():
        sys.exit(f"refusing to review: no results/{run_id}.json")
    return json.loads(path.read_text(encoding="utf-8"))


def answered(rows: dict[str, dict]) -> list[str]:
    return sorted(i for i, r in rows.items() if not r["error"] and not r.get("abstained"))


def build_items(rag_run: str, agent_run: str, rag: dict[str, dict], agent: dict[str, dict]) -> list[dict]:
    """Shuffled (arm, run, id) items with opaque keys in display order."""
    pairs = sorted([("rag", rag_run, i) for i in answered(rag)] + [("agent", agent_run, i) for i in answered(agent)])
    random.Random(SEED).shuffle(pairs)
    width = max(2, len(str(len(pairs))))
    return [{"key": f"P{n:0{width}d}", "arm": arm, "run_id": run, "id": qid}
            for n, (arm, run, qid) in enumerate(pairs, start=1)]


def ask_label() -> bool | None:
    """True (prose refusal), False, or None to quit. There is no skip."""
    while True:
        key = input("prose refusal? [y/n, q to quit]: ").strip().lower()
        if key == "q":
            return None
        if key in KEYS:
            return KEYS[key]


def show(key: str, question: str, text: str, position: str) -> None:
    print(f"===== [{position}] {key} =====")
    print(f"QUESTION:\n{question}\n\nANSWER:\n{text}\n")


def read_partial(path: Path, keys: list[str]) -> dict[str, bool]:
    if not path.is_file():
        return {}
    done = {}
    for row in map(json.loads, path.read_text(encoding="utf-8").splitlines()):
        if row["key"] not in keys or not isinstance(row["prose_refusal"], bool) or row["key"] in done:
            sys.exit(f"{path} has an unexpected row for {row['key']}; refusing to continue")
        done[row["key"]] = row["prose_refusal"]
    return done


def run_prose_review(rag_run: str, agent_run: str) -> None:
    out = review_dir(agent_run)
    final_path, partial_path = out / "labels.jsonl", out / "labels.partial.jsonl"
    manifest_path, map_path = out / "manifest.json", out / "key_map.json"
    if final_path.exists():
        sys.exit(f"the prose-refusal review of {agent_run} is final ({final_path}); relabelling is not allowed")
    rag_payload, agent_payload = load_results(rag_run), load_results(agent_run)
    if rag_payload.get("stage") != "run" or agent_payload.get("stage") != "agent":
        sys.exit("refusing to review: --rag must be a RAG run (stage 'run') and --agent an agent run")
    if rag_payload.get("split") != "held_out" or agent_payload.get("split") != "held_out":
        sys.exit("refusing to review: the prose-refusal review covers held-out runs only (decision 26)")
    for payload in (rag_payload, agent_payload):
        if payload["errors"]["ids"]:
            sys.exit(f"refusing to review: {payload['run_id']} has errors {payload['errors']['ids']}; "
                     "remedy them first")
    if judge_exists(agent_run):
        sys.exit(f"refusing to review: a judge run on {agent_run} already exists; the review must come first "
                 "(decision 26)")

    rag, agent = read_answers(rag_run), read_answers(agent_run)
    golden = {q.id: q for q in load_golden(final=True)}
    if rag.keys() != golden.keys() or agent.keys() != golden.keys():
        sys.exit("refusing to review: both runs must cover exactly the held-out split")
    items = build_items(rag_run, agent_run, rag, agent)
    keys = [item["key"] for item in items]
    key_map = {item["key"]: {k: item[k] for k in ("arm", "run_id", "id")} for item in items}
    manifest = {"rag_run_id": rag_run, "agent_run_id": agent_run, "seed": SEED, "keys": keys,
                "rule": "answered rows (no error, not abstained) of both arms; sorted (arm, id), shuffled with "
                        "the seed; arm hidden; prose refusal = the answer says the evidence is insufficient"}
    out.mkdir(parents=True, exist_ok=True)
    if manifest_path.is_file():
        recorded = json.loads(manifest_path.read_text(encoding="utf-8"))
        if {k: recorded.get(k) for k in manifest} != manifest or \
                json.loads(map_path.read_text(encoding="utf-8")) != key_map:
            sys.exit(f"{manifest_path} does not match these runs; refusing to continue")
    else:
        map_path.write_text(json.dumps(key_map, indent=2) + "\n", encoding="utf-8")
        manifest_path.write_text(json.dumps(
            {**manifest, "git_commit": _git("rev-parse", "HEAD"),
             "started_utc": datetime.now(UTC).isoformat(timespec="seconds")}, indent=2) + "\n", encoding="utf-8")

    done = read_partial(partial_path, keys)
    print(f"prose-refusal review: {len(items)} answers from two runs, shuffled, arm hidden; "
          f"{len(done)} already labelled.")
    print("A prose refusal is an answer whose text says the evidence is insufficient.")
    print("Keys: y prose refusal, n not, q quit (progress is saved; no skip).\n")
    answers = {"rag": rag, "agent": agent}
    with partial_path.open("a", encoding="utf-8") as handle:
        for n, item in enumerate(items, start=1):
            if item["key"] in done:
                continue
            show(item["key"], golden[item["id"]].question, answers[item["arm"]][item["id"]]["text"],
                 f"{n}/{len(items)}")
            label = ask_label()
            if label is None:
                break
            done[item["key"]] = label
            handle.write(json.dumps({"key": item["key"], "prose_refusal": label}) + "\n")
            handle.flush()
            print()
    if len(done) == len(items):
        partial_path.rename(final_path)
        print(f"all {len(items)} labelled; final labels in {final_path}")
    else:
        print(f"{len(done)}/{len(items)} labelled; rerun the same command to continue")
