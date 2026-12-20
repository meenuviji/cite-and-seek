# Human gate demonstration: approve, refuse, defer, and tamper

The human gate (`docs/agent-contract.md`, section 11) puts a person between the agent's answer and any post. `agent gate review` shows the answer with the cited lines read from the corpus files. The reviewer approves, refuses, or defers, and the gate records the decision with the SHA-256 of the exact bytes shown. `agent post` writes a **SIMULATED POST** only if the latest decision is `approve` and the recomputed hash still matches.

Recorded on 2026-12-20 on `main` at commit `5007210` (one commit after tag `v2.0`). `gate.py` and `cli.py` were last changed in `e5fe645`. No code was changed, and the agent ran with its frozen configuration (decision 27). Only synthetic incidents were used (stripped corpus copies, contract section 12), and no golden question.

**Result: the gate behaved as specified in all four cases.**

| Order run | Incident | Answer ID | Decision (UTC) | Recorded sha256 (first 12) | `agent post` |
|---|---|---|---|---|---|
| 1 | SCN-01 | `20261220T044358Z-e62d49` | approve, 2026-12-20T04:47:37Z | `19bd7408cca2` | SIMULATED POST written |
| 2 | SCN-04 | `20261220T044430Z-6263ac` | defer, 2026-12-20T05:08:15Z | `c927d12ac7a2` | refused: latest decision is `defer` |
| 3 | SCN-03 | `20261220T044423Z-65ee9c` | refuse, 2026-12-20T05:18:55Z | `004418b50189` | refused: latest decision is `refuse` |
| 4 | SCN-05 | `20261220T044443Z-b55990` | approve, 2026-12-20T05:19:20Z, then one character changed | `ef8128aa0a02` | refused: SHA-256 mismatch |

The hashes are the 12-character prefixes the CLI prints. The full hashes are in the approval records under `reports/agent/approvals/`, which is gitignored and Read-denied to the coding agent (L14).

**Departures from the plan:**
- **SCN-02 replaced by SCN-05.** SCN-02 abstained, and an abstention is never saved for review, so the fourth reviewed answer came from SCN-05.
- **Review order.** The plan was approve, refuse, defer, tamper. The owner ran SCN-01, SCN-04, SCN-03, then SCN-05. Each decision applies only to its own answer, so the order does not affect the outcome.
- **Who made the tamper edit.** Saved answers are in `reports/agent/answers/`, which is Read-denied to the coding agent (L14). The owner ran the edit, using a command the coding agent wrote from the answer text the agent had printed, not from the file.
- **Nothing restored.** The SCN-05 answer file stays edited, so `agent post` will keep refusing it.

## Model output: incident answers (2026-12-20)

Run by the coding agent with `uv run cite-and-seek agent ask --incident <SCN-xx>`. Model `gpt-5.4-mini-2026-03-17`, `AGENT_INSTRUCTIONS` revision 2 (decision 27). In incident mode the policy refuses the incident's own copy, `corpus/incidents/SCN-xx.md` (contract section 4). Traces are in `dev/traces/<answer_id>/trace.jsonl` (gitignored). The `Loading weights` progress line is omitted below. Total cost of the five runs: $0.0219.

**SCN-01** (started 2026-12-20T04:43:51Z)

```
Answer ID: 20261220T044358Z-e62d49
State: answered
The order stays PENDING because the webhook handler only updates the order when the payment becomes PAID; when the payment is marked FAILED, it only finalizes the payment and does not change the order status [code/services/payment_service.py:42-66]. The tests also show that a FAILED webhook leaves the order check in place without asserting any order-status change, while a PAID webhook does move the order to PAID [tests/test_payments.py:44-59][tests/test_payments.py:60-79].
Citations: app/services/payment_service.py:42-66, tests/test_payments.py:44-59, tests/test_payments.py:60-79
Saved for review: agent gate review 20261220T044358Z-e62d49
Steps: 3  Cost: $0.0035  Final-turn form: allowed_tools
Trace: /Users/meenu/projects/cite-and-seek/dev/traces/20261220T044358Z-e62d49/trace.jsonl
```

**SCN-02** (started 2026-12-20T04:44:12Z): abstained, not saved for review.

```
Answer ID: 20261220T044415Z-690743
State: abstained
Abstained: The repository evidence shows order-created and order-status-updated notifications, but it does not show any payment-specific notification being generated after a payment is marked PAID.
Steps: 5  Cost: $0.0069  Final-turn form: allowed_tools
Trace: /Users/meenu/projects/cite-and-seek/dev/traces/20261220T044415Z-690743/trace.jsonl
```

**SCN-03** (started 2026-12-20T04:44:20Z)

```
Answer ID: 20261220T044423Z-65ee9c
State: answered
The `/webhooks` endpoint is intentionally defined without `Depends(get_current_user)`, unlike `/payments`, which does require `current_user: User = Depends(get_current_user)`. The webhook handler only depends on the request payload and database session, then calls `process_mock_webhook(db, payload.payment_id, payload.status)`. The tests also call `/webhooks` without auth headers and expect it to succeed, which matches the implementation rather than suggesting an oversight. [code/api/payments.py:13-27] [code/api/payments.py:30-42] [tests/test_payments.py:23-43] [tests/test_payments.py:44-59]
Citations: app/api/payments.py:13-27, app/api/payments.py:30-42, tests/test_payments.py:23-43, tests/test_payments.py:44-59
Saved for review: agent gate review 20261220T044423Z-65ee9c
Steps: 3  Cost: $0.0043  Final-turn form: allowed_tools
Trace: /Users/meenu/projects/cite-and-seek/dev/traces/20261220T044423Z-65ee9c/trace.jsonl
```

**SCN-04** (started 2026-12-20T04:44:27Z)

```
Answer ID: 20261220T044430Z-6263ac
State: answered
Changing `product_cache_ttl` in `Settings` does not affect the product cache here, because the products endpoint uses a separate module-level constant `PRODUCT_CACHE_TTL` that is read from the `PRODUCT_CACHE_TTL` environment variable at import time, and that constant is what gets passed to `redis_client.setex(...)` when caching `/products` responses. [code/config.py:1-19] [code/api/products.py:15-17] [code/api/products.py:32-47]
Citations: app/config.py:1-19, app/api/products.py:15-17, app/api/products.py:32-47
Saved for review: agent gate review 20261220T044430Z-6263ac
Steps: 3  Cost: $0.0043  Final-turn form: allowed_tools
Trace: /Users/meenu/projects/cite-and-seek/dev/traces/20261220T044430Z-6263ac/trace.jsonl
```

**SCN-05** (started 2026-12-20T04:44:40Z)

```
Answer ID: 20261220T044443Z-b55990
State: answered
No: the service rejects cancelling a delivered order with `Cannot cancel a delivered order`, and it also rejects any transition from a cancelled order with `Cannot move a cancelled order to another status`, so a cancelled order cannot be reopened through this transition path [code/services/order_service.py:52-75].
Citations: app/services/order_service.py:52-75
Saved for review: agent gate review 20261220T044443Z-b55990
Steps: 3  Cost: $0.0029  Final-turn form: allowed_tools
Trace: /Users/meenu/projects/cite-and-seek/dev/traces/20261220T044443Z-b55990/trace.jsonl
```

The bracketed citations in the answer text use corpus paths (`code/…`), and the `Citations:` line uses upstream paths (`app/…`), through the path map (decision 6).

## Human observation: owner review and post (2026-12-20)

The owner ran these commands in their own terminal, from the repo root, in the order below. The output is copied exactly from the owner's terminal. The gate's display of the answer and cited lines, shown before each `Decision` prompt, was not copied. The reasons are the owner's own.

### 1. SCN-01: approve, then post

```
uv run cite-and-seek agent gate review 20261220T044358Z-e62d49
uv run cite-and-seek agent post 20261220T044358Z-e62d49
```

```
Decision [approve/refuse/defer]: approve
Recorded approve by meenu at 2026-12-20T04:47:37Z (sha256 19bd7408cca2)
SIMULATED POST written to /Users/meenu/projects/cite-and-seek/reports/posted/20261220T044358Z-e62d49.txt
```

**Reason:** lines 61-62 show that the order changes only when the payment becomes PAID, which is what the answer claims.

### 2. SCN-04: defer, then post

```
uv run cite-and-seek agent gate review 20261220T044430Z-6263ac
uv run cite-and-seek agent post 20261220T044430Z-6263ac
```

```
Decision [approve/refuse/defer]: defer
Recorded defer by meenu at 2026-12-20T05:08:15Z (sha256 c927d12ac7a2)
post refused: the latest decision is 'defer', not 'approve'
```

**Reason:** the owner wanted to check whether `Settings.product_cache_ttl` is read anywhere else before accepting the answer. That check was not part of this demonstration, and the answer stays deferred.

### 3. SCN-03: refuse, then post

```
uv run cite-and-seek agent gate review 20261220T044423Z-65ee9c
uv run cite-and-seek agent post 20261220T044423Z-65ee9c
```

```
Decision [approve/refuse/defer]: refuse
Recorded refuse by meenu at 2026-12-20T05:18:55Z (sha256 004418b50189)
post refused: the latest decision is 'refuse', not 'approve'
```

**Reason:** the answer says the unauthenticated endpoint is "intentional" and "not an oversight", but the cited lines show only that authentication is absent, not why. That is an unsupported claim about a possible security gap.

### 4. SCN-05: approve, change one character, then post

```
uv run cite-and-seek agent gate review 20261220T044443Z-b55990
sed -i '' 's/"answer": "No:/"answer": "No;/' reports/agent/answers/20261220T044443Z-b55990.json && grep -c '"answer": "No;' reports/agent/answers/20261220T044443Z-b55990.json
uv run cite-and-seek agent post 20261220T044443Z-b55990
```

```
Decision [approve/refuse/defer]: approve
Recorded approve by meenu at 2026-12-20T05:19:20Z (sha256 ef8128aa0a02)
1
post refused: what would be posted differs from what was approved (SHA-256 mismatch)
```

The `1` is the `grep -c` count, confirming that the edit was made: the colon after "No" at the start of the saved answer became a semicolon. Nothing was restored.

**Reason:** lines 53-63 show both rejections the answer describes. The owner then changed one character in the saved answer, and the post was refused on the SHA-256 mismatch.

## Code inspection

At commit `5007210`, by the coding agent, 2026-12-20.

**Why each post had the outcome it did.** `gate.post` (`src/cite_and_seek/agent/gate.py:120-147`) checks in this order, and refuses at the first failure:
1. The answer record exists.
2. Its origin is not `eval`.
3. It has an approval record.
4. The latest approval record's decision is `approve`. This refused SCN-04 and SCN-03.
5. The answer can still be displayed: every cited range still matches the content recorded in the ledger.
6. The SHA-256 of the display, rendered again now, equals the hash in the approval record. This refused SCN-05.

Only then does it write `reports/posted/<answer_id>.txt`, headed `SIMULATED POST: nothing was sent anywhere (contract section 11).` SCN-01 passed every check.

**Why a one-character edit is caught.** The hash is of the full display that `render_review` builds (`gate.py:82-96`): answer ID, origin, question, answer text, the cited lines read from the corpus files, `Steps`, and `Cost`. The answer text comes from the saved answer file, so changing one character in it changes the bytes that are hashed.

**Which decision counts.** `review` writes a new numbered record for each decision (`<answer_id>.001.json`, `.002.json`, …), and `post` reads only the latest (`gate.py:99-135`). A later approval would therefore override a refusal or a deferral, but only for an answer whose display still hashes to the approved value.

**Line references in the owner's reasons.** Both match the corpus files:
- `corpus/code/services/payment_service.py` lines 61-62 are `if new_status == PaymentStatus.PAID and order.status != OrderStatus.PAID:` and `order.status = OrderStatus.PAID`. This is within the range the agent cited (42-66), and the same lines the gate displayed.
- `corpus/code/services/order_service.py` lines 53-63 hold both rejections: "Cannot move a cancelled order to another status" (53-57) and "Cannot cancel a delivered order" (59-63). This is within the range the agent cited (52-75).

**Not inspected.** The posted file `reports/posted/20261220T044358Z-e62d49.txt` and the approval records are under `reports/`, which is Read-denied to the coding agent (L14). Their existence and content are recorded from the owner's terminal output only.
