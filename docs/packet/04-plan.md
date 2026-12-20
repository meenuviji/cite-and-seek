# 04. Plan: how the agent runs

The agent was specified in [`docs/agent-contract.md`](../agent-contract.md) (commit `84c18bb`), implemented after its failing tests (`cf1e581`), and frozen in decision 27 ([`docs/decisions.md`](../decisions.md#27-frozen-v20-agent-configuration), commit `1c7b510`). No agent code changed between the freeze and the held-out run: `git diff --stat 1c7b510 77c024a -- src/cite_and_seek/agent` is empty ([`README.md`](../../README.md#verify-our-claims)). Line links below are to that frozen code.

## The loop

One question, one fresh run: [`run_question`](../../src/cite_and_seek/agent/loop.py#L451-L463) builds a new ledger, policy and budget ([`loop.py`](../../src/cite_and_seek/agent/loop.py#L263-L295)), then repeats ([`loop.py`](../../src/cite_and_seek/agent/loop.py#L383-L448)):

1. **Build the request.** Instructions (revision 2, sha256 `d774d48f…`, [`loop.py`](../../src/cite_and_seek/agent/loop.py#L34-L44)), the conversation so far, all five tools, `tool_choice` `required`, `parallel_tool_calls` false. On the final turn, only `propose_answer` and `abstain` are allowed ([`loop.py`](../../src/cite_and_seek/agent/loop.py#L217-L227)).
2. **Count input tokens, check the budget,** then call the model with bounded retries ([`loop.py`](../../src/cite_and_seek/agent/loop.py#L305-L337)).
3. **Check the budget for the tool call** ([`loop.py`](../../src/cite_and_seek/agent/loop.py#L397-L402)), **then the policy** ([`loop.py`](../../src/cite_and_seek/agent/loop.py#L404-L415)).
4. **Act:** end the run (`abstain`), validate (`propose_answer`), or run an investigation tool and record what it returned in the ledger ([`loop.py`](../../src/cite_and_seek/agent/loop.py#L356-L381)).
5. **Trace** the step to `trace.jsonl` ([`loop.py`](../../src/cite_and_seek/agent/loop.py#L298-L302)) and feed the result back to the model.

## Tools

| Tool | Behaviour | Code |
|---|---|---|
| `semantic_search(query)` | Frozen v1.0 retriever, top 5 chunks, each with path and line range | [`tools.py`](../../src/cite_and_seek/agent/tools.py#L107-L111) |
| `grep(pattern)` | Case-insensitive literal search, at most 20 hits | [`tools.py`](../../src/cite_and_seek/agent/tools.py#L73-L87) |
| `read_file(path, start, end)` | Numbered lines, at most 200 per call | [`tools.py`](../../src/cite_and_seek/agent/tools.py#L90-L104) |
| `propose_answer(answer, citations)` | Ends the turn with an answer for validation | [`loop.py`](../../src/cite_and_seek/agent/loop.py#L421-L438) |
| `abstain(reason)` | Ends the run with an abstention | [`loop.py`](../../src/cite_and_seek/agent/loop.py#L417-L419) |

Tool schemas: [`loop.py`](../../src/cite_and_seek/agent/loop.py#L53-L71) (sha256 `3c76bc7b…`, decision 27).

## Budget

Checked before every model call and every tool call ([`budget.py`](../../src/cite_and_seek/agent/budget.py)):

- **8 counted tool calls** per question. Investigation tools and refused calls count; `propose_answer` and `abstain` do not ([`budget.py`](../../src/cite_and_seek/agent/budget.py#L59-L68)). After the 8th, one final turn restricted to `propose_answer` or `abstain` ([`budget.py`](../../src/cite_and_seek/agent/budget.py#L83-L84)).
- **$0.50 per question:** cost so far plus an upper bound for the next call (counted input plus 4,096 output tokens) ([`budget.py`](../../src/cite_and_seek/agent/budget.py#L28-L31), [`budget.py`](../../src/cite_and_seek/agent/budget.py#L70-L77)).
- **$25 per evaluation run,** checked before any question ([`budget.py`](../../src/cite_and_seek/agent/budget.py#L34-L40)).
- **120 seconds per question.** Tools check the deadline cooperatively; the model call's timeout is the time left ([`budget.py`](../../src/cite_and_seek/agent/budget.py#L52-L57), [`tools.py`](../../src/cite_and_seek/agent/tools.py#L52-L54)).
- **At most 2 failed validations** per question ([`loop.py`](../../src/cite_and_seek/agent/loop.py#L25)).

## Terminal states

Every run ends in exactly one of three states ([`loop.py`](../../src/cite_and_seek/agent/loop.py#L184-L206), contract [section 7](../agent-contract.md#7-terminal-states)):

1. **`answered`**: a `propose_answer` that passed validation.
2. **`abstained`**: a call to `abstain`. Only this counts as an abstention.
3. **`halted`**, with one recorded reason ([`loop.py`](../../src/cite_and_seek/agent/loop.py#L23-L24)):

| Halt reason | When | Code | Test |
|---|---|---|---|
| `budget` | An investigation tool after the 8th counted call, or the cost bound would exceed $0.50 | [`loop.py`](../../src/cite_and_seek/agent/loop.py#L325-L328), [`loop.py`](../../src/cite_and_seek/agent/loop.py#L397-L402) | [`test_agent_loop.py`](../../tests/test_agent_loop.py#L79-L92) |
| `wallclock` | 120 s used up: every call is refused, `abstain` included; a tool or request timeout | [`loop.py`](../../src/cite_and_seek/agent/loop.py#L310-L311), [`loop.py`](../../src/cite_and_seek/agent/loop.py#L442-L444) | [`test_agent_loop.py`](../../tests/test_agent_loop.py#L93-L100) |
| `policy_refusals` | The third refused call in one run | [`loop.py`](../../src/cite_and_seek/agent/loop.py#L407-L412) | [`test_agent_loop.py`](../../tests/test_agent_loop.py#L101-L109) |
| `no_tool_call` | A reply without a tool call (a backstop; `tool_choice` is `required`); no retry | [`loop.py`](../../src/cite_and_seek/agent/loop.py#L390-L393) | [`test_agent_loop.py`](../../tests/test_agent_loop.py#L110-L116) |
| `api_error` | A non-transient API error, or transient errors after 2 retries | [`loop.py`](../../src/cite_and_seek/agent/loop.py#L312-L317) | [`test_agent_loop.py`](../../tests/test_agent_loop.py#L117-L121) |
| `validation_failed_twice` | A second failed `propose_answer` | [`loop.py`](../../src/cite_and_seek/agent/loop.py#L427-L433) | [`test_agent_loop.py`](../../tests/test_agent_loop.py#L73-L78) |

A halted run is never counted as an abstention ([`test_agent_loop.py`](../../tests/test_agent_loop.py#L122)). On the held-out run, 0 of 11 questions halted ([`docs/RESULTS-v2.0.md`](../RESULTS-v2.0.md#2-headline-verdict-supported)).

## Stop condition and validation

A run never stops because the model says it is done. Each `propose_answer` is validated ([`validator.py`](../../src/cite_and_seek/agent/validator.py#L33-L67)):

- **Format:** non-empty answer, at least one citation, each `path:start-end` with 1 ≤ start ≤ end, and the bracketed citations in the text exactly equal to the `citations` list.
- **Evidence:** every cited line lies in a range the ledger records as **read** ([`ledger.py`](../../src/cite_and_seek/agent/ledger.py#L61-L72)).
- **Path:** every cited path maps to its upstream path through [`path_map.py`](../../src/cite_and_seek/path_map.py).

A failure gets one retry with feedback; a second failure halts ([`loop.py`](../../src/cite_and_seek/agent/loop.py#L427-L438)).

## Refusal paths

- **Policy refusal:** a tool not on the allowlist, a tool not offered in a fault-injection run, malformed arguments, a pattern over 200 characters, a range over 200 lines, or a path outside `corpus/` ([`policy.py`](../../src/cite_and_seek/agent/policy.py#L69-L113)). The refusal reason is returned to the model and traced; the third halts the run.
- **Tool error, not a refusal:** a missing file or a start line past the end of the file returns an error to the model and the run continues ([`tools.py`](../../src/cite_and_seek/agent/tools.py#L24-L25), [`loop.py`](../../src/cite_and_seek/agent/loop.py#L445-L446)).
- **Fault injection refused in evaluation:** `run_question(..., evaluation=True)` refuses a fault ([`loop.py`](../../src/cite_and_seek/agent/loop.py#L268-L269)); `agent ask` allows it only with `--dev` or `--incident` ([`agent/cli.py`](../../src/cite_and_seek/agent/cli.py#L77-L78)).

## State: the evidence ledger

The ledger is the agent's only state ([`ledger.py`](../../src/cite_and_seek/agent/ledger.py), contract [section 6](../agent-contract.md#6-evidence-ledger-ledgerpy)):

- Every chunk from `semantic_search` and every range from `read_file` is recorded as **read**, with the SHA-256 of its lines joined by `\n` ([`ledger.py`](../../src/cite_and_seek/agent/ledger.py#L45-L52)).
- Every `grep` hit is recorded as **seen**, never read ([`ledger.py`](../../src/cite_and_seek/agent/ledger.py#L54-L56)).
- The gate re-reads each cited range and refuses if its hash no longer matches ([`gate.py`](../../src/cite_and_seek/agent/gate.py#L65-L79)).

### Why there is no cross-question memory

A fresh ledger is built for every question ([`loop.py`](../../src/cite_and_seek/agent/loop.py#L278)), and nothing else persists between questions. The reasons:

- **Evaluation integrity.** With memory, a later question could be answered from evidence gathered for an earlier one, so per-question results would depend on question order and could not be compared with one-shot RAG, which has no memory either (decision 26 requires the arms to differ only in one-shot retrieval against an agentic loop, [`docs/decisions.md`](../decisions.md#26-v20-preregistration-agent-vs-frozen-rag-v10)).
- **Citation validity.** The validator accepts only lines read in this run. Remembered evidence would be read in an earlier run, against file content that might since have changed.
- **Leakage.** Golden questions are run one after another; memory would carry one golden question's text and findings into the next.
