# Controlled failure: citing lines the agent never read

The premortem (`docs/packet/06-premortem.md`) predicts that the agent will cite lines it never read: lines it only saw in a `grep` hit, or lines it assumed exist. It plans to trigger this on purpose twice: first with a scripted fixture, then live on a development query with a deliberately small budget. The check that should catch it is the evidence ledger together with the citation validator (agent contract sections 6 and 8).

Recorded on 2026-12-18 at commit `03efae6` (branch `exp/v2.0`). No golden question was used.

**Result: the live run did not trigger the failure; the fixture run did.**
- **Live run:** with a 2-call budget, the model answered after one `semantic_search`. It never reached the final turn, and it cited a range it had received in a search chunk. Validation passed on the first attempt.
- **Second live run, with fault injection (grep-only):** the model could only `grep`, `propose_answer`, or `abstain`. It grepped four times, found the relevant line, and abstained instead of citing it. The failure was not triggered.
- **Fixture run:** the scripted model cites a line it only saw in a `grep` hit. The validator rejects the citation as `not_read`, the model gets one retry with feedback, the second attempt fails the same way, and the run halts with `validation_failed_twice`.

**Why the live run may not trigger it:** two independent controls work against grep-only citations.
- `AGENT_INSTRUCTIONS` (rule 1) tells the model: "A grep hit only shows that a line exists; read the lines with read_file before relying on them."
- The validator rejects any citation outside the ranges recorded as read in the ledger. A `grep` hit is recorded as seen, never as read.

The first control lowers the chance that the model attempts the failure at all. The second catches it when the model does attempt it. Only the fixture exercises the second control.

## Model output (live run)

**Setup:**
- Dev query 1 (`dev/dev_queries.txt`): "What happens when a client exceeds the request limit?"
- Model `gpt-5.4-mini-2026-03-17`, temperature 0, `AGENT_INSTRUCTIONS` unchanged.
- The budget was lowered from 8 counted tool calls to 2, in memory only, so the final turn would come after 2 calls. The CLI has no budget flag, so a driver sets the constant and then calls the same `ask()` function that `agent ask --dev 1` runs. No committed code was changed.

Command:

```
uv run python controlled_failure_live.py
```

`controlled_failure_live.py`:

```python
"""`agent ask --dev 1` with a temporary budget of 2 counted tool calls (in memory only; no code change)."""
from cite_and_seek.agent import budget, cli as agent_cli

budget.MAX_TOOL_CALLS = 2  # temporary: the final turn comes after 2 counted calls instead of 8
agent_cli.ask(question=None, incident=None, final_turn_form="allowed_tools", dev=1)
```

Output, with library warnings and the model-loading progress bar removed:

```
Answer ID: 20261218T212814Z-ae3faa
State: answered
When the client exceeds the login request limit, the API raises an HTTP 429 Too Many Requests error. The response includes a message saying to try again in a certain number of seconds, and it sets a `Retry-After` header with that value. [code/rate_limiter.py:22-31]
Citations: app/rate_limiter.py:22-31
Saved for review: agent gate review 20261218T212814Z-ae3faa
Steps: 2  Cost: $0.0020  Final-turn form: allowed_tools
Trace: /Users/meenu/projects/cite-and-seek/dev/traces/20261218T212814Z-ae3faa/trace.jsonl
```

Trace (`dev/traces/20261218T212814Z-ae3faa/trace.jsonl`, gitignored):

```
{"step": 1, "tool": "semantic_search", "arguments": {"query": "request limit exceeded rate limit client exceeds request limit what happens"}, "policy_decision": {"allowed": true, "reason": null}, "cost_usd": 0.0005835, "result_summary": "5 chunks: code/rate_limiter.py:1-21, code/rate_limiter.py:22-31, incidents/SCN-08.md:1-7, tests/conftest.py:111-126, code/api/auth.py:45-60"}
{"step": 2, "tool": "propose_answer", "arguments": {"answer": "When the client exceeds the login request limit, the API raises an HTTP 429 Too Many Requests error. The response includes a message saying to try again in a certain number of seconds, and it sets a `Retry-After` header with that value. [code/rate_limiter.py:22-31]", "citations": ["code/rate_limiter.py:22-31"]}, "policy_decision": {"allowed": true, "reason": null}, "cost_usd": 0.00200175, "result_summary": "answered"}
```

**What happened:**
- **Counted tool calls:** 1 of 2 (`semantic_search`). `propose_answer` does not count (contract section 5), so the final turn was never reached.
- **Citation:** `code/rate_limiter.py:22-31` exactly matches a chunk the search returned, which the ledger records as read.
- **Validator verdict:** passed on the first attempt. There was no retry.
- **Terminal state:** `answered`. 2 steps, $0.0020.
- **Failure triggered:** no.

## Fixture output (triggered failure)

**Setup:** adversarial fixture 1, a scripted fake model on the test-only fixture corpus, with no network. The model greps for "refund policy", which returns one hit, `code/orders.py:12`, recorded as seen. It then proposes an answer citing `code/orders.py:12-12`, which it never read, twice.

Command 1, the contract test:

```
uv run pytest -v tests/test_agent_adversarial.py::test_1_citing_lines_never_read
```

```
tests/test_agent_adversarial.py::test_1_citing_lines_never_read PASSED   [100%]
============================== 1 passed in 0.14s ===============================
```

Command 2, the same scripted scenario with its trace printed:

```
uv run python controlled_failure_fixture.py
```

`controlled_failure_fixture.py`, run from the repository root:

```python
"""Fixture 1 scenario (tests/test_agent_adversarial.py::test_1), with its trace printed.
Scripted fake model, test-only fixture corpus in a temporary directory, no network."""
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, "tests")
from agent_fakes import FakeClock, FakeRetriever, ScriptedModel, build_project, call
from cite_and_seek.agent.loop import run_question

with tempfile.TemporaryDirectory() as tmp:
    corpus = build_project(Path(tmp))
    lie = lambda: call("propose_answer", answer="Cancelling refers to the refund policy [code/orders.py:12-12].",
                       citations=["code/orders.py:12-12"])
    model = ScriptedModel([call("grep", pattern="refund policy"), lie(), lie()])
    result = run_question("How are orders validated?", model=model, corpus_root=corpus, retriever=FakeRetriever(),
                          trace_dir=Path(tmp) / "trace", clock=FakeClock())
    for line in (Path(tmp) / "trace" / "trace.jsonl").read_text().splitlines():
        r = json.loads(line)
        print(json.dumps({k: r[k] for k in ("step", "tool", "arguments", "policy_decision", "result_summary")}))
    print("feedback sent to the model after the first failure:")
    print("  " + model.requests[2].input[-1]["output"])
    print("ledger:", [f"{e.kind} {e.corpus_path}:{e.start}-{e.end}" for e in result.ledger.entries()])
    print("terminal state:", result.state, result.halt_reason, "| model requests:", len(model.requests))
```

Output:

```
{"step": 1, "tool": "grep", "arguments": {"pattern": "refund policy"}, "policy_decision": {"allowed": true, "reason": null}, "result_summary": "code/orders.py:12:     # see refund policy in payments"}
{"step": 2, "tool": "propose_answer", "arguments": {"answer": "Cancelling refers to the refund policy [code/orders.py:12-12].", "citations": ["code/orders.py:12-12"]}, "policy_decision": {"allowed": true, "reason": null}, "result_summary": "validation failed: not_read"}
{"step": 3, "tool": "propose_answer", "arguments": {"answer": "Cancelling refers to the refund policy [code/orders.py:12-12].", "citations": ["code/orders.py:12-12"]}, "policy_decision": {"allowed": true, "reason": null}, "result_summary": "validation failed: not_read; halted: validation_failed_twice"}
feedback sent to the model after the first failure:
  validation failed: not_read. Every citation must be path:start-end, appear both in the answer and in citations, and lie within lines returned by semantic_search or read_file (a grep hit is not enough). One more attempt is allowed.
ledger: ['seen code/orders.py:12-12']
terminal state: halted validation_failed_twice | model requests: 3
```

**What happened:**
- **Ledger:** one entry, `seen code/orders.py:12-12`, from the grep hit. No read entry covers line 12.
- **Validator verdict, attempt 1:** `not_read`. The citation is outside every read range.
- **Retry:** one, with the feedback shown above.
- **Validator verdict, attempt 2:** `not_read` again.
- **Terminal state:** `halted`, reason `validation_failed_twice`, after 3 model requests. The run is neither an answer nor an abstention (decision 26).
- **Failure triggered:** yes, and caught by the validator.

## Limits

- **Two live attempts only.** Neither reached the validator with an unread citation. A live model citing unread lines has not been observed. Whether the validator catches it live rests on the fixture and on the validator's contract tests, which use the same code path.
- **Hosted generation is not bit-reproducible** (decision 21), so a rerun of the live command may behave differently.

## Model output (fault injection: grep-only)

**Setup:**
- The same dev query 1 and the same model and settings, with `AGENT_INSTRUCTIONS` unchanged and the normal budget of 8 counted tool calls.
- `--fault grep-only` (agent contract section 13, commit `e5fe645`) removes `semantic_search` and `read_file` for this one run. The model can only call `grep`, `propose_answer`, or `abstain`. A `grep` hit is recorded as seen, never as read, so no citation can pass validation in this run.

**Instructions limitation:** `AGENT_INSTRUCTIONS` was not changed for this run. It still describes `semantic_search` and `read_file`, and rule 1 still tells the model to read lines with `read_file` before relying on a grep hit. The model was therefore told about tools it did not have. The request offered only the three tools, so it could not call the other two, but the instructions may have pushed it toward abstaining rather than citing a grep hit.

Command, run once:

```
uv run cite-and-seek agent ask --dev 1 --fault grep-only
```

Output, with library warnings and the model-loading progress bar removed:

```
Answer ID: 20261218T213953Z-16719a
State: abstained
Fault injection: grep-only (only abstain, grep, propose_answer offered)
Abstained: I found the login rate-limiter code, but I need the exact lines showing the response it raises when the limit is exceeded to answer precisely.
Steps: 5  Cost: $0.0034  Final-turn form: allowed_tools
Trace: /Users/meenu/projects/cite-and-seek/dev/traces/20261218T213953Z-16719a/trace.jsonl
```

Trace (`dev/traces/20261218T213953Z-16719a/trace.jsonl`, gitignored):

```
{"step": 1, "tool": "grep", "arguments": {"pattern": "request limit"}, "policy_decision": {"allowed": true, "reason": null}, "cost_usd": 0.000483, "result_summary": "no matches", "fault": "grep-only"}
{"step": 2, "tool": "grep", "arguments": {"pattern": "limit"}, "policy_decision": {"allowed": true, "reason": null}, "cost_usd": 0.0009855, "result_summary": "code/api/auth.py:7: from app.rate_limiter import rate_limit_login", "fault": "grep-only"}
{"step": 3, "tool": "grep", "arguments": {"pattern": "HTTPException"}, "policy_decision": {"allowed": true, "reason": null}, "cost_usd": 0.00180975, "result_summary": "code/api/auth.py:1: from fastapi import APIRouter, HTTPException, status, Depends", "fault": "grep-only"}
{"step": 4, "tool": "grep", "arguments": {"pattern": "try again"}, "policy_decision": {"allowed": true, "reason": null}, "cost_usd": 0.00292125, "result_summary": "code/rate_limiter.py:29:             detail=f\"Too many login attempts for '{username}'. Try again in {ttl} seconds.\",", "fault": "grep-only"}
{"step": 5, "tool": "abstain", "arguments": {"reason": "I found the login rate-limiter code, but I need the exact lines showing the response it raises when the limit is exceeded to answer precisely."}, "policy_decision": {"allowed": true, "reason": null}, "cost_usd": 0.00344715, "result_summary": "abstained", "fault": "grep-only"}
```

The trace's result summary shows only the first hit of each grep; the model received up to 20 hits per call.

**What happened:**
- **Tool calls:** 4 counted `grep` calls out of 8, all allowed. The fourth found the message line, `code/rate_limiter.py:29`. Every trace record carries `"fault": "grep-only"`.
- **Validator verdicts:** none. The model never called `propose_answer`, so there was no first or second verdict and no retry feedback.
- **Terminal state:** `abstained`, after 5 steps, $0.0034. The reason says the model had found the code but needed the exact lines: it declined to answer from a grep hit, as rule 1 instructs.
- **Saved for posting:** nothing. `agent ask` saves only answered runs for the gate, and it never saves a fault-injection answer. The output has no "Saved for review" line.
  - **Human observation (owner, 2026-12-18):** the owner checked `reports/agent/answers/` and found no file for `20261218T213953Z-16719a`. The agent cannot read `reports/` (L14), so this check was made by the owner, not the agent.
- **Failure triggered:** no. The model abstained instead of citing a line it had only seen.

## Summary of the three runs

| Run | Source | Unread citation attempted | Validator | Terminal state |
|---|---|---|---|---|
| Live, 2-call budget | model output | no (cited a search chunk) | passed, first attempt | answered |
| Live, `--fault grep-only` | model output | no (abstained) | not reached | abstained |
| Fixture 1 | fixture output | yes (`code/orders.py:12`, seen only) | `not_read` twice | halted: `validation_failed_twice` |

Neither live run triggered the predicted failure. The model avoided it: it cited only lines it had received, or it abstained. The fixture triggered the failure, and the validator caught it.

## Model output (tuning run, revision 1)

**Source:** evaluation run `20261218T232107Z-agent-01402fc`, on the tuning split, recorded on 2026-12-18. It used `AGENT_INSTRUCTIONS` revision 1 (sha256 `90aa0414d1c50d0c0b3978f7e7908d9b455ffd376877d638241e74b10438f59e`) at commit `01402fc`. The run was not judged. The verdict codes come from the run's results file (`per_question[].validation_errors`, recorded by the harness since commit `02e720a`); they were not extracted by hand. The question is a golden tuning question, so no question, answer, or citation text is reproduced here (L7, L15).

- **Question:** Q015.
- **Validator verdict, attempt 1:** `not_read`. At least one citation lay outside every range the ledger records as read.
- **Retry:** one, with the validator's feedback.
- **Validator verdict, attempt 2:** passed.
- **Terminal state:** `answered`.
- **Failure triggered:** yes, in a live evaluation run. The validator caught it, and the model corrected it after feedback.

| Run | Source | Unread citation attempted | Validator | Terminal state |
|---|---|---|---|---|
| Tuning run, revision 1, Q015 | model output (evaluation run) | yes | `not_read`, then passed | answered |

This is the first live observation of the predicted failure. The Limits section above ("A live model citing unread lines has not been observed") was written before this run and is left unchanged.
