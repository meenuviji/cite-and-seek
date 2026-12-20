# 03. Action surface map

Everything the agent (the model inside the loop) can read, write and send, and the authority each action needs. The specification is [`docs/agent-contract.md`](../agent-contract.md); the frozen configuration is decision 27 ([`docs/decisions.md`](../decisions.md#27-frozen-v20-agent-configuration)). Line links are to the code as frozen.

**Summary:** the agent can only read files under `corpus/`. It has no write tool. Its only outbound traffic is the model API call made by the loop. The only write that reaches anyone is a **simulated post**, a local file written by a separate command that a human runs after approving the answer at the gate.

## Read

| Action | What it reaches | Authority needed | Limits | Code |
|---|---|---|---|---|
| `semantic_search(query)` | Top 5 chunks of the frozen v1.0 index of `corpus/` | Policy allowlist; budget not exhausted | k = 5; counts toward the 8 calls | [`tools.py`](../../src/cite_and_seek/agent/tools.py#L107-L111) |
| `grep(pattern)` | Lines of non-hidden files under `corpus/` that contain a literal string | Policy allowlist and pattern check; budget | Case-insensitive literal, at most 20 hits, pattern at most 200 characters; symlinks out of the corpus are skipped | [`tools.py`](../../src/cite_and_seek/agent/tools.py#L57-L87), [`policy.py`](../../src/cite_and_seek/agent/policy.py#L79-L84) |
| `read_file(path, start, end)` | Numbered lines of one file under `corpus/` | Policy: path canonicalized, symlinks resolved, must stay under `corpus/`, not hidden, not excluded; budget | At most 200 lines per call | [`tools.py`](../../src/cite_and_seek/agent/tools.py#L90-L104), [`policy.py`](../../src/cite_and_seek/agent/policy.py#L98-L113) |

Not reachable by any tool: `evaluation/`, `reports/`, `.env`, `dev/`, `src/`, and anything outside the repository ([`policy.py`](../../src/cite_and_seek/agent/policy.py#L18-L28); tested in [`tests/test_agent_policy.py`](../../tests/test_agent_policy.py#L34-L65)). In incident mode, the incident's own corpus copy is also refused ([`policy.py`](../../src/cite_and_seek/agent/policy.py#L111-L112)).

## End the turn

| Action | Effect | Authority needed | Code |
|---|---|---|---|
| `propose_answer(answer, citations)` | Hands an answer to the validator. Nothing is written by the tool itself | Policy argument check; validator must pass (every citation within read lines) | [`loop.py`](../../src/cite_and_seek/agent/loop.py#L421-L438) |
| `abstain(reason)` | Ends the run with an abstention | Policy argument check; refused after the 120 s wall clock | [`loop.py`](../../src/cite_and_seek/agent/loop.py#L417-L419) |

## Write

**The agent has no write tool.** The allowlist holds exactly the five tools above ([`policy.py`](../../src/cite_and_seek/agent/policy.py#L6)); any other name, such as `write_file` or `post`, is refused and traced, and three refusals halt the run ([`policy.py`](../../src/cite_and_seek/agent/policy.py#L65-L71); tested by fixtures 4 and 5, [`tests/test_agent_adversarial.py`](../../tests/test_agent_adversarial.py#L63-L82)).

The loop and CLI, not the model, write these local files:

| Write | Written by | When | Who can read it |
|---|---|---|---|
| `trace.jsonl`, one line per step | The loop | Every step of every run | Evaluation and free-text runs: `reports/`, not Claude Code. Dev and incident runs: `dev/traces/` ([`agent/cli.py`](../../src/cite_and_seek/agent/cli.py#L75-L94)) |
| Saved answer `reports/agent/answers/<id>.json` | `agent ask` | Only an answered demo run without fault injection ([`agent/cli.py`](../../src/cite_and_seek/agent/cli.py#L102-L112)) | Owner |
| Approval record `reports/agent/approvals/<id>.NNN.json` | `agent gate review` | A human types approve, refuse or defer ([`gate.py`](../../src/cite_and_seek/agent/gate.py#L103-L117)) | Owner |
| **Simulated post** `reports/posted/<id>.txt` | `agent post` | Only after the human gate (below) | Owner |

### The only write that leaves the loop: the simulated post

`agent post <answer_id>` is a separate command a human runs. It writes a local file headed `SIMULATED POST: nothing was sent anywhere (contract section 11).` ([`gate.py`](../../src/cite_and_seek/agent/gate.py#L15)). It refuses unless all of these hold ([`gate.py`](../../src/cite_and_seek/agent/gate.py#L120-L147)):

1. the answer record exists;
2. its origin is `demo`, not `eval`;
3. there is an approval record;
4. the latest decision is `approve`;
5. every cited range still matches the ledger hash;
6. the SHA-256 of the display, rendered again, equals the approved hash.

Authority: the human reviewer's `approve`, bound to the exact bytes shown ([`05-gates.md`](05-gates.md#the-human-gate)). It was exercised on 2026-12-20: one post written, three refused ([`evidence/gate-demonstration.md`](evidence/gate-demonstration.md)).

## Send

| Outbound call | Made by | Authority needed | Limits | Code |
|---|---|---|---|---|
| OpenAI Responses API (token count and generation) | The loop, once per turn | `OPENAI_API_KEY` in `.env`; per-question cost bound and wall clock checked before each call | `store` false; `max_retries=0` plus at most 2 retries on 429, 5xx and connection errors; $0.50 and 120 s per question; $25 per evaluation run | [`loop.py`](../../src/cite_and_seek/agent/loop.py#L129-L181), [`loop.py`](../../src/cite_and_seek/agent/loop.py#L305-L337), [`budget.py`](../../src/cite_and_seek/agent/budget.py#L34-L77) |
| Hugging Face Hub | Nobody during a run | — | The embedding model loads with `HF_HUB_OFFLINE=1`; a test asserts loading needs no network | [`tools.py`](../../src/cite_and_seek/agent/tools.py#L114-L127), [`tests/test_agent_tools.py`](../../tests/test_agent_tools.py#L76) |

The agent cannot send email, open URLs, call other APIs or post anywhere. The judge (Gemini) is called by the evaluation harness after the agent run, not by the agent ([`02-data-boundary.md`](02-data-boundary.md#what-leaves-the-machine)).
