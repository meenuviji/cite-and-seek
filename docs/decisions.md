# Decision Log

Decisions agreed for Cite & Seek. Status is `accepted` or `pending`; pending decisions need human sign-off before work that depends on them.

## 1. Eval files locked; golden set unreadable to Claude
**Decision:** `evaluation/questions/**` and `evaluation/synthetic_incidents/**` are locked by Edit deny rules in `.claude/settings.json`, and Read is denied on `evaluation/questions/golden_set.json`. Integrity is verified at every checkpoint, and before every commit, with `git diff --quiet v0.0 -- evaluation/questions evaluation/synthetic_incidents && echo PASS || echo FAIL`, which must print `PASS`. The owner runs the check, not the agent: before each commit, Claude asks the owner to run it and waits for the result.
**Rationale:** Deny rules stop accidental edits and keep golden content out of Claude's context, preventing leakage into tunable parameters. The git diff catches changes the deny rules cannot, such as scripts or git operations. The owner runs it for separation of duties: the audited party does not run the audit.
**Amended:** originally `git diff --stat …` with no stated runner. The agent's attempts to run it were denied, most likely because the Read deny rules on the locked paths cover `git diff` on them, which is consistent with this separation.
**Amended (2026-12-18), owner-run leakage check (L6 exception):** `scripts/check_leakage.py` checks that no golden question and no incident expected answer appears in `corpus/`, which the agent searches with `grep` and `read_file` (agent contract section 13). The owner runs it as `uv run python scripts/check_leakage.py`, before the first tuning-split agent run and again before the held-out run.
- **What it searches for:** the text of every golden question, from both splits, loaded through `load_golden` with its hash and split checks, and every incident `expected_answer`, loaded through `load_incidents`. It searches every corpus file listed by `list_corpus_paths`.
- **How it matches:** case-insensitive, with runs of whitespace collapsed on both sides, so a copy re-wrapped across lines is still found. It finds verbatim copies only, not paraphrases.
- **What it prints:** only the counts searched, the number of matches, and for each match the question or incident ID and the corpus path, then `PASS` or `FAIL`. It never prints golden or incident text.
- **Pass condition:** the match count must be 0. The script exits 1 on any match.
- **Who runs it:** only the owner. The script refuses to start inside a Claude Code session (when `CLAUDECODE` is set), and the agent never runs it. No test reads golden data.
- **Why it is an exception:** L6 allows golden and incident originals to be read only by the grader and the strip script, and this is a third reader.
- **Rationale:** the agent's tools search the corpus directly, so any golden text copied into `corpus/` would reach the agent verbatim. Separation of duties is the same as for the integrity check: the audited party does not run the audit.
**Status:** accepted

## 2. Stripped incident copies for the corpus
**Decision:** Original incident reports stay locked in `evaluation/synthetic_incidents/`. A committed script generates stripped copies into `corpus/incidents/` for indexing, keeping the original filenames (`SCN-xx.md`). Each copy keeps only `scenario`, `hypothetical_situation`, and `label`; `expected_evidence`, `expected_answer`, `real_file`, `real_function`, and `real_observable_behavior` are removed. The script's guard confirms exactly those 3 keys survive and no stripped key remains.
**Rationale:** The originals contain expected answers and evidence; indexing them directly would leak ground truth into retrieval. A real incident ticket describes symptoms, not the verified root-cause location; the `real_*` fields are scoring ground truth.
**Amended:** originally stripped only `expected_*` fields; `real_*` fields added before Commit A.
**Review:** The script's warn-only check flagged SCN-04 and SCN-07, whose kept text contains a whole word from their `real_function` values. The owner reviewed both and judged them not to be leaks: in SCN-04 the match is the config class the developer edited, which is part of the reported symptom; in SCN-07 it is the generic word "migration". Neither names a root-cause function. The owner also confirmed that no golden question references an incident file (`grep -c "SCN-"` on `golden_set.json` returned 0), so stripping cannot affect golden answerability.
**Status:** accepted

## 3. Incident scoring
**Decision:** Implemented in v0.2. Each incident's query is its `scenario` plus `hypothetical_situation`. Retrieval is scored as a hit when the incident's normalized `real_file` (decision 13) is in the top k. The answer is scored by the LLM judge (decision 14) against `expected_answer`. Leave-one-out (decision 11) excludes every chunk whose source is the incident's own file, not a single chunk, so it stays correct if chunking changes; exclusion happens in the grader, and the retriever interface stays `search(question: str, k)` (L8). Incidents are reported as a separate set, kept out of the golden split (decision 17), and never used to choose between configurations.
**Rationale:** A real ticket carries symptoms, so the query uses only the fields kept in the corpus copy. File-level exclusion keeps leave-one-out independent of chunk size, which v0.3 will vary. Ten scenarios are too few to steer configuration choices.
**Amended:** originally deferred to v0.2; accepted with the owner's file-level exclusion change.
**Status:** accepted

## 4. Embedding model
**Decision:** `all-MiniLM-L6-v2` (sentence-transformers) is the naive baseline embedding model. Its input limit is 256 tokens.
**Rationale:** It is a small, widely used local model that fits the fixed sentence-transformers decision and gives a conventional baseline to measure later changes against.
**Status:** accepted

## 5. Vector store
**Decision:** In-memory numpy brute-force cosine search, behind a swappable interface.
**Rationale:** Brute force is exact search, and a vector database adds no measurable benefit at this corpus size. The interface keeps a later swap possible if a measured need appears.
**Status:** accepted

## 6. Baseline chunking
**Decision:** Fixed-size chunks of about 200 MiniLM tokens, no overlap, applied to all file types. Each chunk carries its line range, `corpus_path` (relative to `corpus/`), and `source_path` (the upstream repo path). Citations display `source_path`. The corpus-to-upstream mapping is the explicit table in `src/cite_and_seek/path_map.py`, derived from the code itself (import statements) and from upstream config at a pinned commit (`alembic.ini`, root file listing), never from the golden set.
**Rationale:** The size is set by the embedding model's 256-token input limit, not by tuning. Carrying both path forms lets recall@k be computed in v0.2 against golden paths written in either form (see decision 13).
**Amended:** originally a single path relative to `corpus/`. The owner's check found golden paths in both upstream (`app/…`) and corpus-relative (`code/…`) forms.
**Corpus coverage:** `app/database.py` and `app/redis_client.py` are imported by the code but absent from the corpus. The owner checked that the golden set references `database.py` 0 times and `redis_client` once, in an unanswerable question, so its absence is intended and correct.
**Verification (upstream `aa86f56`):** All 24 files under `code/`, `tests/`, and `migrations/` are byte-identical to their mapped upstream files, so their line ranges are valid upstream line ranges. `docs/architecture.md` is derived from the upstream `README.md` (131 of its 142 non-blank lines appear verbatim in the README) but is a non-contiguous selection with 2 added header lines, so its line numbers do not correspond to `README.md`. It stays corpus-only (`source_path` = `docs/architecture.md`) to keep citations accurate. If golden evidence cites `README.md`, the v0.2 grader reports a failed mapping (decision 13), and the owner decides whether to add a file-level `README.md` → `docs/architecture.md` equivalence.
**Status:** accepted

## 7. Smoke testing
**Decision:** Smoke testing uses a separate dev set written by the developer, never golden questions.
**Rationale:** Developing against golden questions would leak the eval set into design choices and inflate measured results.
**Status:** accepted

## 8. Environment
**Decision:** Python 3.12, uv, and `pyproject.toml` at the repo root. `corpus/docs/requirements.txt` belongs to the corpus, not this project.
**Rationale:** One project manifest at the root keeps project dependencies separate from upstream corpus content.
**Status:** accepted

## 9. Generation LLM
**Decision:** `claude-haiku-4-5-20251001` via the Anthropic API, temperature 0, pinned model ID.
**Rationale:** Abstention is a headline metric and requires strong instruction-following under uncertainty. A small model keeps retrieval failures visible in the metrics. The pinned ID and stable limits make runs reproducible.
**Comparison:** Done by the owner, as CLAUDE.md requires. Alternatives considered: a GPT-class small model (comparable, no advantage here); Gemini Flash free tier (rate limits and unpinned aliases hurt reproducibility for repeated eval runs); a local model via Ollama (weaker abstention would confound the headline metric).
**Superseded as default:** by decision 20 (Anthropic organization on hold). Haiku stays selectable with `--generator haiku`.
**Secrets:** The API key lives in `.env`, created by the owner. Claude never reads, prints, or echoes `.env` or its contents; code loads it with python-dotenv at runtime only.
**Status:** accepted

## 10. README count discrepancy
**Decision:** Not yet resolved. `evaluation/README.md` is left unchanged while the discrepancy is reviewed.
**Rationale:** The README's corpus size figures don't match a direct file count; the owner is reviewing it separately.
**Status:** pending

## 11. Leave-one-out incident scoring
**Decision:** In v0.2, when an incident scenario is scored, its own stripped copy in `corpus/incidents/` is excluded from retrieval.
**Rationale:** The scenario query is drawn from the same incident text that is indexed, so the incident would otherwise retrieve itself and inflate the score.
**Note:** SCN-07's `hypothetical_situation` hints at its cause, so it may score high in v0.2 even with leave-one-out.
**Status:** accepted

## 12. Chunk sizes at or below 128 tokens
**Decision:** Not yet run. v0.3 candidate: test chunk sizes at or below 128 tokens against the 200-token baseline (decision 6).
**Rationale:** `all-MiniLM-L6-v2` was trained on 128-token sequences; the 256-token input limit does not mean longer inputs embed well.
**Status:** pending

## 13. Grader path normalization
**Decision:** In v0.2, the grader normalizes every path on both sides before comparing: strip a leading `./` and `corpus/`, then map through the committed table (`src/cite_and_seek/path_map.py`) to one canonical form. It reports counts only: how many golden paths needed normalization, and how many failed to map. Any failed mapping stops the run.
**Rationale:** Golden paths appear in upstream, corpus-relative, `corpus/`-prefixed, and `./` forms. Comparing without normalization would score correct retrievals as misses.
**Status:** accepted

## 14. LLM judge
**Decision:** Implemented in v0.2. The LLM judge is Gemini Flash via Google AI Studio on the free tier, with a pinned model ID, temperature 0. The judge client retries with backoff on rate-limit errors. *(Billing tier: see the 2026-12-16 amendment below.)*
**Rationale:** A judge from a different model family than the generator avoids self-preference bias. The free tier's data-use terms are not a material risk, because the golden set is already public in this repository. Free-tier rate limits are acceptable for judging, which is a small, infrequent workload. *(Billing tier: see the 2026-12-16 amendment below.)*
**Fallback:** If free-tier limits or terms become a problem, a local open-source judge via Ollama, behind the same judge interface. If the fallback is used, every run being compared is re-judged with the new judge and the calibration (decision 15) is repeated, so scores from different judges are never compared directly. *(Billing tier: see the 2026-12-16 amendment below.)*
**Known tradeoff:** The golden set is public, so future models may train on it. The closed-book baseline (L13) helps detect this: a rise in closed-book accuracy signals contamination.
**Amended:** originally the paid tier, on the grounds that free-tier terms risked the test set entering training data. Reversed by the owner because the golden set is already public.
**Model ID:** `gemini-3.8-flash`, pinned in v0.2 Commit F. Rule: the newest stable Gemini Flash model, with no `preview`, `exp`, `lite`, `image`, `tts`, or `live` suffix. Chosen from the models list endpoint on the owner's account (model names only, 2026-10-26). Also excluded: the unpinned aliases `gemini-flash-latest` and `gemini-2.5-flash-native-audio-latest`, and the separate `gemini-omni-*` family. Remaining stable Flash IDs were `gemini-2.5-flash` and `gemini-3.5` to `gemini-3.8-flash`; `gemini-3.8-flash` is the newest and was pinned first. **Substituted:** on 2026-10-26 `gemini-3.8-flash` and `gemini-3.7-flash` returned HTTP 503 UNAVAILABLE through every retry, including for a 5-token probe, so the judge runs on `gemini-3.6-flash`, the newest stable Flash model that was serving (decision 19). The `google-genai` SDK is added in Commit F. The owner adds `GEMINI_API_KEY` to `.env`.
**Judge input:** The judge receives each question's `expected_facts` alongside its `ground_truth_answer`, and the judge prompt instructs it to check the candidate against each expected fact.
**Labels:** `correct`, `partial`, or `incorrect` against the reference answer, with a one-sentence reason written to `reports/` only. The judge prompt was approved as a draft; its final text is in `src/cite_and_seek/eval/judge.py` (v0.2 Commit F).
**Amended (2026-12-16), billing tier:** The judge's `GEMINI_API_KEY` is on a Tier 1 paid billing account, effective 2026-12-16. The free-tier daily limit (20 `generate_content` requests for `gemini-3.6-flash`, decision 19) no longer applies, so a judge run is expected to finish in one session. The judge model, temperature, and prompt are unchanged, so judge results before and after the change come from the same judge. Retry with exponential backoff on HTTP 429, 5xx, and timeouts is kept, because Tier 1 still enforces per-minute rate limits. Judge calls are now billed per token, so judge results record token counts and cost, with an upper-bound cost check before any request (added in v0.3).
**Amended (2026-12-16), judge cost:** Judge runs record cost and refuse to start above a cost limit. Prices for `gemini-3.6-flash`, Standard tier, in USD per million tokens, as stated on Google's official pricing page. The output price includes thinking tokens.

| In effect (UTC dates, inclusive) | Input | Cached input | Output | Source | Accessed |
|---|---|---|---|---|---|
| through 2026-12-31 | $0.75 | $0.075 | $3.75 | https://ai.google.dev/gemini-api/docs/pricing (served from https://aistudio.google.com/docs/pricing) | 2026-12-16 |
| from 2027-01-01 | $1.50 | $0.15 | $7.50 | https://ai.google.dev/gemini-api/docs/pricing (served from https://aistudio.google.com/docs/pricing) | 2026-12-16 |

Each judge request is priced with the row in effect on its own UTC date, so a run that crosses a price change is costed exactly. Each judgment row in `reports/` records the request's prompt, cached, output, and thinking tokens, its cost, and the price row used. `results/` records the totals, the price table, and the limit. A request that is retried records only the response that succeeded. A response that is billed but does not parse keeps its usage. A resumed run whose earlier rows have no usage records reports `cost_complete: false` instead of estimating them. Before any judge request, the run computes an upper bound: the counted input of every request it will send, at the uncached price, plus the model's maximum output (`output_token_limit`, read from the API) for each request, at the output price. It refuses to start if the bound exceeds **$20**, a judge limit separate from the generator's $3 (decision 21). The output is bounded by the model's maximum because the judge sets no output cap, and adding one would change the judge. The input count is an estimate: the Gemini API's `count_tokens` does not accept `system_instruction`, so the system prompt is counted once as plain text and added to each request. The judge's model, temperature, prompt, and settings are unchanged, so the resume check and the calibration (decision 15) are unaffected. If the maximum output is about 65,000 tokens (typical for Flash models; the run records the real value), the bound is about $0.25 per request at the 2026 prices and $0.49 at the 2027 prices, so $20 covers a full tuning-split judge run at either.
**Status:** accepted

## 15. Judge calibration
**Decision:** Implemented in v0.2. Before the judge is trusted, the owner hand-grades a sample of about 15 answers, and the grader reports judge-human agreement as percent agreement plus the 3x3 confusion counts (judge label by owner label). Cohen's kappa is not a headline metric at this sample size.
**Sampling:** Fixed by the owner on 2026-11-16, before any owner label was recorded. The eligible answers are the answerable tuning-split questions whose answer in the official generation run is neither abstained nor a generation error. Their IDs are sorted and then shuffled with `random.Random(2026)`; the owner grades in that order until 15 are labeled. A skipped answer is recorded as skipped and the next one in the order is shown. The sample comes from the generated answers, not from judge results, so grading does not wait for the judge.
**Blinding:** `eval calibrate grade` never reads or shows judge output, and the owner's label file (`reports/calibration/<generation_run_id>/owner_labels.jsonl`) holds only IDs and owner labels. `eval calibrate score --judge-run <id>` runs only on a finished judge run and compares labels only on the IDs the owner labeled. Owner-labeled IDs without a judge label are excluded and listed. Aggregates, confusion counts, and disagreement IDs go to `results/` (L15).
**L7 exception:** `eval calibrate grade` prints golden questions, reference answers, and expected facts, because the owner must see them to grade. The owner runs it in their own terminal, never through the agent's session.
**Acceptance rule:** Fixed by the owner on 2026-12-14, after grading and before any agreement number was seen. The "uncalibrated" label comes off judge-based numbers only if both conditions hold: at least 12 of the 15 owner labels agree with the judge's label, and the judge marked `correct` at most 1 answer the owner labelled `incorrect`. Cohen's kappa is reported but does not decide. The owner labels for generation run `20261210T214118Z-run-c2c0cfb` come from a single grading pass by a single grader (the owner), so they measure agreement with one person's judgment, not inter-rater reliability.
**Outcome (2026-12-14):** Scored with judge run `20261210T214242Z-judge-c2c0cfb` (calibration result `20261215T023850Z-calibration-8139f26`). Agreement was 15 of 15, and the judge marked `correct` 0 answers the owner labelled `incorrect`, so the rule is met. Cohen's kappa is 1.00, reported only. Confusion counts, judge by owner: 11 correct, 1 partial, and 3 incorrect, all on the diagonal.
**Scope:** The "uncalibrated" label comes off the RAG correctness numbers only. It stays on both closed-book judge results (the knowledge variant and the abstention variant) and on RAG gain, which depends on the knowledge variant's judge labels. The sample held only RAG answers, and only 1 of them was partial, while the knowledge variant's judge labels are mostly `partial` and `incorrect`.
**Limits:** The Wilson lower bound on 15 of 15 is 0.80. The second condition was tested on only 3 answers the owner labelled `incorrect`. The labels come from one grading pass by one grader.
**Rationale:** An uncalibrated judge's scores cannot be distinguished from judge error. With about 15 items, kappa is unstable, while raw agreement and confusion counts show exactly where the judge and the owner differ.
**Status:** accepted

## 16. Retrieval metrics
**Decision:** Implemented in v0.2. The headline retrieval metrics are file-level. recall@k is the fraction of a question's golden evidence files found among the top-k chunks' `source_path`s after normalization (decision 13), averaged over questions. hit@k is the fraction of questions with at least one golden evidence file in the top k. Both are reported at k = 1, 3, 5, and 10, alongside MRR; the pipeline's k stays 5. Line-level overlap is reported as a secondary metric only if the golden schema includes line ranges.
**Rationale:** File-level matching is robust to chunk boundaries, which v0.3 will vary. Reporting several k values describes the retrieval curve without tuning k.
**Status:** accepted

## 17. Golden split and reporting
**Decision:** Implemented in v0.2, before any tuning. A fixed-seed 80/20 split of golden question IDs into a tuning split and a held-out split, generated by `scripts/split_golden.py` with seed 2026. The split (IDs only) is committed to `evaluation/splits/golden_split.json`. v0.2 to v0.5 use the tuning split only; the held-out split stays untouched until v1.0. Incidents stay out of the split. Every rate is reported with raw counts and a 95% Wilson confidence interval.
**Stratification:** Fixed before any counts were seen, and applied by the script rather than chosen by hand:
- The unanswerable questions are always one stratum, never split by category.
- Answerable questions are split by category only if every answerable category cell has at least 5 questions. A missing category counts as its own category value, under the same test, with no exemptions. Otherwise the answerable questions are one stratum.
- Each stratum holds out `round(0.2 × n)` questions, using Python's round-half-to-even. The actual held-out total is reported and may not be exactly 20%.
**Access:** The script refuses to overwrite an existing split. After the split file is created, an Edit deny on `/evaluation/splits/**` locks it. The grader loads only tuning-split IDs by default; held-out IDs load only with an explicit `--final` flag, used once at v1.0.
**Rationale:** Implements L10. The split leaves about 6 unanswerable questions for tuning and 2 held out, so one abstention moves the rate by roughly 17 or 50 points; raw counts and intervals keep small-sample rates from being over-read. Fixing the seed and stratification rule before any counts are seen keeps the split from being chosen by its outcome. The at-least-5 cell test keeps strata large enough to hold out at least one question each.
**Amended:** originally "stratified by answerable vs unanswerable, and by category if the schema has one". The owner fixed the seed, stratification rule, rounding, file lock, and `--final` gate before the split was generated.
**Status:** accepted

## 18. Judge faithfulness gap
**Decision:** Known gap, not yet addressed. The judge (decision 14) measures agreement with the reference answer, not faithfulness to the retrieved chunks, so unsupported extra claims are not penalized. Citation validity (v0.2) only checks that each citation points at a retrieved chunk, not that the chunk supports the claim.
**Rationale:** Recorded so v0.2 correctness scores are not read as faithfulness scores. Addressing it is planned for a later checkpoint.
**Status:** pending

## 19. v0.2 submission-sprint deviations
**Decision:** To finish v0.2 in one session, the owner approved these departures from the rules above. Each applies to v0.2 only.
- **One integrity check before the final push**, instead of one before every commit (decision 1). The check is cumulative against `v0.0`, so a single `PASS` before the push covers every v0.2 commit.
- **No Gate 3 wait.** The final judge prompt was shown and then run without waiting for approval.
- **Judge uncalibrated.** The owner's hand-grading (decision 15) was not done. Every judge-based number is labeled "uncalibrated" wherever it appears. Superseded: owner calibration done; see decision 15 outcome (RAG correctness only).
- **Incident scoring limited to retrieval** (decision 3). Incident answers were not generated or judged.
- **Commits F to I landed as one commit** instead of one per step.
- **Merge into `main` deferred.** v0.2 is not yet merged into `main`. It is pushed as the `v0.2` branch for backup, and will be merged directly with a merge commit, not through a pull request, after answer correctness and the closed-book baseline are complete.
- **Judge model substituted and accepted** (decision 14): `gemini-3.6-flash` instead of `gemini-3.8-flash`. On 2026-10-26, `gemini-3.8-flash` and `gemini-3.7-flash` returned HTTP 503 UNAVAILABLE through every retry, so the agent chose the newest stable Flash model that was serving. On 2026-11-16 the owner accepted it, on the condition that it is a stable model name with no `preview` or `exp` suffix, which it is. Every v0.2 judge result, including resumed runs, uses `gemini-3.6-flash`; `eval judge --resume` refuses to continue if the model, temperature, or prompt changes.
- **Answer correctness pending.** The free tier allows 20 `generate_content` requests for `gemini-3.6-flash` (`generate_content_free_tier_requests, limit: 20`); grading the 27 non-abstained answerable answers needs more. The first run stopped at question 28 of 36 with HTTP 429 RESOURCE_EXHAUSTED and wrote no result. `eval judge --resume <judge_run_id>` now continues an interrupted judge run, after checking that the judge model, temperature, prompt hash, and source run are unchanged, so one judge can finish across quota windows. Mixing judges is not allowed (decision 14).
- **Dev-query overlap (L12) compared against tuning-split questions only**, consistent with the tuning-only rule for v0.2.
- **Closed-book baseline (L13) not run.** The Anthropic API rejected the closed-book run with `organization_on_hold` ("This organization has been disabled"). The RAG answers had already been generated on 2026-10-14. RAG gain over closed-book is pending until API access is restored.
**Rationale:** Submission deadline. The deviations are recorded so every v0.2 number is read with its actual evidence standard.
**Status:** accepted

## 20. Generation LLM moved to a local Ollama model
**Decision:** The default generator is `qwen2.5:7b-instruct` served by Ollama on the local machine, through Ollama's HTTP API at `http://localhost:11434` (`/api/chat`), called with `httpx`, which the project already uses. No new dependency. Temperature 0, seed 2026, `num_ctx` 6144, `num_predict` 4096. The model is pinned by tag and by the full digest that `ollama list` abbreviates (`845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e`, Q4_K_M, 7.6B parameters). The generator refuses to start if the local digest differs. Every results file records the tag, digest, seed, and `num_ctx` in its run configuration, and generation runs also record the Ollama server version. The Haiku generator (decision 9) stays in the code and is selected with `--generator haiku` on `ask` and `eval run`.
**Reason:** The Anthropic organization is on hold (`organization_on_hold`, decision 19) with no expected date for restored access, so Haiku can no longer generate.
**Comparison:**

| Option | Answer quality | Cost | Account risk | Reproducibility | Latency |
|---|---|---|---|---|---|
| Claude Haiku 4.5 (decision 9) | Reference for v0.2 | Paid per token ($1 / $5 per million input / output tokens) | Blocked: organization on hold, no expected date | Pinned model ID | Hosted API |
| Claude through Bedrock or Vertex | Same model as Haiku | Paid per token through the cloud provider | Not used while the Anthropic appeal is pending; adds a cloud account | Pinned model ID | Hosted API |
| OpenAI GPT-5.4 mini | Closest to Haiku of the available options | Paid per token | New account dependency | Hosted by the vendor, who controls model availability | Hosted API |
| `qwen2.5:7b-instruct` on Ollama | Weaker than the others | Free | None: no account | Open weights pinned by digest, run locally | Laptop-bound |

**Choice:** The owner chose Ollama and accepted the quality tradeoff: it is the only option that is free, needs no account, and cannot be withdrawn by a vendor.
**Model family:** The judge is Gemini (decision 14). A generator from a non-Google family (Qwen, from Alibaba) keeps the generator and judge in different families, so the judge's self-preference bias cannot favor the answers it grades.
**Context window:** Ollama silently drops the start of a prompt longer than `num_ctx`, and silently shifts the context if the prompt plus the answer outgrows it. Every request therefore sets `num_ctx` and `num_predict` explicitly, and the run configuration records both, along with every input to the sizing rule. `num_ctx` is sized from the prompt template and the corpus only, never from golden questions:
- Fixed prompt: 226 tokens. This is the system prompt, chat template, and empty `<context>` and `<question>` wrappers.
- Retrieved chunks: 1067 tokens, the sum of the 5 largest corpus chunks (k = 5), each counted inside its `<chunk>` tag. The five are 221, 219, 216, 206, and 205 tokens, out of 111 chunks.
- Question allowance: 256 tokens, a fixed constant not derived from golden questions.
- Margin: 64 tokens, for tokens that merge differently where chunks and the question join the template.
- Output allowance: 4096 tokens. The same constant is sent as `num_predict`, so the output space reserved in `num_ctx` and the actual output cap cannot disagree.

The total is 5709 tokens, rounded up to the next multiple of 1024: `num_ctx` = 6144. Counts are in the pinned model's own tokens, measured on 2026-12-10 by `scripts/size_context.py`. Ollama has no tokenize endpoint, so each count is the `prompt_eval_count` of a 1-token request with the model's full 32768-token window, which cannot truncate the prompt being counted. The script exits with an error if the configured constants no longer match the prompt template or corpus.
**Pre-flight check:** Before any answer is generated, every run counts every one of its real prompts, on whichever split is running, and stops if the largest prompt + `num_predict` exceeds `num_ctx`. It records the largest prompt and the headroom, and it never changes `num_ctx`. If any request still reaches `num_ctx`, the run stops and writes no result instead of recording a per-question error. If a prompt does not fit, for example a question longer than its allowance or a larger k, the run stops before any answer, and `num_ctx` is changed only by an amendment to this decision.
**Warm-up:** Before every run and every `ask`, one 1-token request loads the model with the run's `num_ctx` (a different `num_ctx` makes Ollama reload the model). It is excluded from latency and from every result, and the run configuration records `warm_up.done`.
**Cost and latency:** Cost per query is recorded as 0: the model runs locally and has no per-token price. Latency is recorded per query in `reports/runs/<run_id>/answers.jsonl`, with mean, median, and p90 in `results/`. Every results file records the machine (chip, RAM, OS) because local latency depends on the hardware; the current machine is an Apple M5 with 16 GB.
**Consequence:** Every v0.2 generation result (2026-10-14), every judge result on those answers, and the closed-book baseline must be rerun with this generator before v0.3. The judge reruns are limited by the free-tier Gemini quota (decision 19), so they may need several quota windows.
**Limitations:**
- The model is weaker than Haiku. Answer correctness, citation format, and abstention behavior may all be worse.
- Haiku numbers are not comparable to Ollama numbers. Decision 9 rejected a local model because weaker abstention would confound the headline metric. That concern now applies only to comparisons with the historical Haiku run. v0.2 is rerun on this generator, so v0.2 and v0.3 share one generator, and abstention changes between them come from the pipeline. Abstention results describe this generator, not RAG in general.
- Latency is laptop latency, not production latency. Other work on the machine affects timings.
- The RAG gain over closed-book (L13) may be inflated: a 7B model knows less in closed-book mode than a frontier model, so the gap from adding retrieval may look larger than it would with a stronger generator.
- A 4-bit quantized model run with a fixed seed is reproducible on this machine and Ollama version, but may not give identical outputs on other hardware or Ollama versions.
**Superseded as default:** by decision 21 (GPT-5.4 mini). Ollama stays selectable with `--generator ollama`, with every setting above unchanged. The consequence above transfers to decision 21: the reruns use GPT-5.4 mini, and no Ollama run is an official baseline.
**Status:** accepted

## 21. Generation LLM moved to OpenAI GPT-5.4 mini
**Decision:** The default generator is OpenAI GPT-5.4 mini through the Responses API, pinned to the dated snapshot `gpt-5.4-mini-2026-03-17`, never the `gpt-5.4-mini` alias. The snapshot ID was taken from the models list endpoint on the owner's account on 2026-12-10. Settings: temperature 0, reasoning effort `none`, `max_output_tokens` 4096 (the same output cap as the other generators), `truncation` `disabled`, and `store` false. The SDK is `openai==3.60.0`, released 2026-11-26, the newest release at least two weeks old on 2026-12-10. The API key is `OPENAI_API_KEY` in `.env`. Claude never reads, prints, logs, or commits it.
**Reason:** The plan now has a v2.0 that compares an agentic-search system with this RAG pipeline. Both arms must use one model, so that the comparison measures the system and not the model. Small local models are unreliable at multi-step tool use, so the shared model must be a hosted API model. Running v1.0 on that model makes v1.0's RAG results the RAG arm of v2.0 without a rerun.
**Choice:** GPT-5.4 mini, chosen by the owner. Haiku (decision 9) stays blocked by the Anthropic organization hold (decision 19).
**Why not a Google model:** The judge is Gemini (decision 14). A Gemini generator would let the judge's self-preference bias favor the answers it grades. GPT-5.4 mini (OpenAI) keeps the generator and judge in different families.
**What stays:** The Ollama generator (decision 20) is a selectable secondary generator (`--generator ollama`) for a later small-model comparison. Haiku stays selectable (`--generator haiku`). Neither changes.
**Determinism:** Checked against the live API on 2026-12-10. The model accepts `temperature` only when reasoning effort is `none`: with `low` it returns HTTP 400 "Unsupported parameter: 'temperature' is not supported with this model". `minimal` is not a supported effort; the supported efforts are `none`, `low`, `medium`, `high`, and `xhigh`. The server default effort is already `none`, but both settings are sent on every request, so a change to the server default cannot change a run. With effort `none` the model spends no reasoning tokens. Temperature 0 on a hosted API is not guaranteed bit-identical across calls, and the Responses API has no seed parameter, so a rerun may differ slightly.
**Snapshot recording:** Every answer row records the model ID the response reported. Every generation results file records the sorted set of those IDs as `generation.response_models`, next to the pinned ID, so a change on the vendor's side shows up in `results/`.
**Context window:** The published limit is 400,000 tokens, with at most 128,000 output tokens. The pre-flight rule of decision 20 applies unchanged, and it is never sized from golden questions. Before any answer, every run counts every one of its real prompts with the API's token-count endpoint (`responses.input_tokens.count`, with the same model, instructions, input, reasoning, and truncation settings as generation). The run stops if the largest prompt + 4096 exceeds 400,000. The run configuration records the largest prompt and the headroom. `truncation` `disabled` makes the API reject an oversized prompt instead of silently dropping input. At current prompt sizes (about 1,000 tokens) the check has wide headroom; it is there to catch a change in k, chunk size, or prompt.
**Cost and latency:** Prices published by OpenAI on 2026-12-10, per million tokens: $0.75 input, $0.075 cached input, and $4.50 output. Each answer row in `reports/` records input, cached input, output, and reasoning tokens, its cost, and its latency. `results/` records the totals and the mean, median, and p90 latency. Before any answer, the run computes an upper-bound cost: every prompt's counted input at the uncached price, plus a full 4096-token answer per prompt at the output price. It refuses to start if that bound exceeds $3. The bound is about $0.019 per question, so $3 covers about 160 questions. The run configuration records the bound and the limit. `ask` applies the same checks to its single prompt.
**Consequence:** The official v0.2 baseline runs on GPT-5.4 mini: the generation run, the judge run on its answers, and the closed-book baseline (L13). No Ollama run is an official baseline. Haiku results (2026-10-14) stay historical and are not compared with GPT-5.4 mini results. The judge reruns are still limited by the free-tier Gemini quota (decision 19). *(Billing tier: see decision 14's 2026-12-16 amendment.)*
**Smoke test (2026-12-10):** Two dev queries (decision 7), no golden questions. One answerable query was answered with a valid citation, and one unanswerable query was abstained on. Total cost $0.0019; latency 1.2 to 1.3 seconds each.
**Comparison:** Options for a generator shared by the v1.0 RAG and v2.0 agent arms, as CLAUDE.md requires.

| Option | Cost (per million input / output tokens) | Latency | Operational burden | Lock-in risk |
|---|---|---|---|---|
| OpenAI GPT-5.4 mini (chosen) | $0.75 / $4.50; about $0.001 per smoke query | Hosted API; 1.2 to 1.3 s per smoke query | New account and API key; no local resources | Vendor controls snapshot availability; the dated snapshot pins behavior until it is retired |
| OpenAI GPT-5.4 nano | $0.20 / $1.25 | Hosted API | Same as mini | Same as mini; a weaker tier, so less reliable at multi-step tool use for v2.0 |
| Claude Haiku 4.5 (decision 9) | $1 / $5 | Hosted API | Blocked: Anthropic organization on hold | Pinned ID, but currently unavailable |
| Gemini Flash | Free tier, 20 requests per day for the judge model (decision 19) | Hosted API | Quota already used by the judge | Same family as the judge: self-preference bias |
| `qwen2.5:7b-instruct` on Ollama (decision 20) | Free | Laptop-bound | Local server and model pull | None: open weights pinned by digest; unreliable at multi-step tool use, so unfit for the v2.0 agent arm |

**Limitations:**
- Hosted generation is not bit-reproducible (see Determinism).
- The vendor can retire the snapshot. A retirement before v2.0 would force a rerun of the RAG arm on a new snapshot, recorded by an amendment to this decision.
- GPT-5.4 mini knows more than a 7B model in closed-book mode, so the RAG gain over closed-book (L13) may look smaller than it would with the Ollama generator.
**Status:** accepted

## 22. Closed-book baseline correction (L13)
**Decision:** The closed-book baseline has two variants, both on the same model, snapshot, and settings as the RAG run, and neither sees retrieved chunks.
- **Abstention variant** (the original L13 run, kept unchanged, `--closed-book`): its prompt tells the model to abstain unless it knows the answer. It is reported as abstention discipline: how often the model refuses without evidence, as raw counts on answerable and unanswerable questions. It is no longer the reference for RAG gain.
- **Knowledge variant** (new, `--closed-book-knowledge`, stage `knowledge`): its prompt names the repository (Franklindot04/ecommerce-api) and tells the model to answer from its own knowledge, with no abstention rule and no citation rule. The user message is the same `<question>` block as the abstention variant. It is judged by the same judge (`gemini-3.6-flash`, decision 14) with the same prompt.

RAG gain is reported against the knowledge variant. Both gain rows, against each variant, are reported as a paired difference in correct rate over the answerable tuning-split questions. Each has a Newcombe hybrid score interval (Newcombe 1998, method 10, built from the Wilson interval of each rate), and beside it the counts of questions only RAG got right and only the closed-book variant got right. Each correct rate is reported with raw counts and a 95% Wilson interval. The Newcombe implementation reproduces the published interval for the Fagerland, Lydersen, and Laake (2014) paired example (−0.507 to −0.026).
**Reason:** In the official v0.2 run, the abstention variant abstained on all 36 answerable questions. It therefore measured the abstention instruction, not the model's knowledge, and "RAG gain over closed-book" was a comparison against zero. The repository is named because the model cannot use what it knows about a codebase it is not told the name of. Without the name, a low score could again reflect the prompt instead of the model's knowledge. The knowledge variant is the strongest honest closed-book baseline, and it is the contamination guard decision 14 relies on.
**Scope:** The knowledge variant is implemented for the official generator (`openai`) only. The judge grades answerable questions only, as for every run. On unanswerable questions, the knowledge variant's answers are reported only as a count of questions it answered instead of abstaining.
**Status:** accepted

## 23. Roadmap revised after v0.2
**Decision:** The roadmap from v0.3 to v1.0 is replaced.
- **v0.3:** An abstention-prompt experiment with one variant, preregistered (L11) before it runs. It replaces the original v0.3 chunking experiment.
- **v1.0:** One final run on the held-out split (decision 17) with a frozen configuration, a failure taxonomy, and `docs/RESULTS.md`. No deployment.
- **Moved to after v1.0:** chunking experiments (including decision 12), hybrid retrieval and reranking, and deployment.
- **v2.0:** Unchanged (decision 21).

The former v0.4 (hybrid search and reranking) moves to after v1.0. The former v0.5 is dropped as a separate checkpoint: every run already records cost and latency (decision 21), and abstention behavior is the subject of v0.3.
**Rationale:** In the official v0.2 run (`results/v0.2-summary.md`), false abstention was the largest failure that can be fixed: 8 of 36 answerable tuning-split questions were abstained on, 5 of them with a correct file among the top 5 chunks. The answer format and citations already work: 0 of 14 abstentions violated the format, and 46 of 46 citations matched a retrieved chunk. Retrieval ranking is a real but separate problem: hit@1 is 9/36 = 25% against hit@5 of 31/36 = 86%. That gap justifies trying chunking, hybrid retrieval, and reranking later, but the evidence already reaches the generator, so an abstention prompt is the more direct fix. One variant keeps the experiment a single-variable change on a tuning split with only 36 answerable and 6 unanswerable questions.
**Status:** accepted

## 24. v0.3 preregistration: abstention-prompt experiment
**Decision:** Preregistered (L11) on 2026-12-16, before any v0.3 run. Tuning split only (decision 17); the held-out split is not touched.
**Hypothesis:** The abstention instruction in the generation system prompt is too strict. Relaxing it recovers false abstentions where the evidence was retrieved, without adding wrong answers or losing correct refusals.
**Single variable:** The abstention criterion of `SYSTEM_PROMPT` (`src/cite_and_seek/generation.py`). Everything else is identical to the official v0.2 run `20261210T214118Z-run-c2c0cfb`: model snapshot `gpt-5.4-mini-2026-03-17`, temperature 0, reasoning effort `none`, retrieval, k = 5, chunks, the citation rule, the `ABSTAIN:` output format, and the judge (`gemini-3.6-flash`, decision 14 prompt). The v0.2 prompt stays the default; the variant is selected explicitly.
**Change:** The last sentence of rule 1 ("If answering would require guessing or filling a gap the chunks leave open, treat the answer as not contained in the chunks.") is removed. Rule 3's condition ("If the chunks do not contain enough information to answer the question, reply with exactly one line and nothing else:") is replaced by: "Answer if the retrieved chunks directly support the core of the answer, even if some details are missing. State plainly which parts the chunks do not support. Abstain only if no chunk supports the core answer. To abstain, reply with exactly one line and nothing else:" The `ABSTAIN:` line and "Do not combine an abstention with a partial answer." are unchanged. Both sentences set the abstention criterion, so they change together as one variable; changing rule 3 alone would leave the prompt contradicting itself.
**Primary metric:** False abstentions on the 36 answerable tuning questions. Baseline 8/36 (Q001, Q011, Q015, Q021, Q031, Q033, Q034, Q035). Target subset, the false abstentions with a correct file in the top 5: Q015, Q021, Q033, Q034, Q035.
**Guard metrics** (baselines from `results/v0.2-summary.md`): judged incorrect on answerable, 3/36 (Q003, Q009, Q041); correct abstentions on unanswerable, 6/6; abstention-format violations, 0/14; answers with an invalid citation, 0/28; answers with no citation, 0/28.
**Keep rule**, applied exactly as written. The variant is kept only if all hold:
1. False abstentions are 5/36 or fewer.
2. Judged incorrect is 4/36 or fewer (a rise of at most 1), using owner labels where the owner check applies.
3. Correct abstentions on unanswerable are 5/6 or more (a fall of at most 1).
4. At most 1 question has an abstention-format violation, an invalid citation, or no citation (baseline 0 for each).

Otherwise the v0.2 prompt stays.
**Owner check:** The owner grades every answerable question that went from abstention in the official v0.2 run to an answer in the variant, in their own terminal (the L7 exception, as in decision 15), and records the labels before seeing any judge output on the variant. For these questions the owner's label (`correct`, `partial`, or `incorrect`) replaces the judge's label in every case, and rule 2 and all reported correctness counts use it.
**Noise control:** In the same session as the variant, the v0.2 prompt is rerun on the tuning split with every other setting unchanged. Against the official v0.2 run, only rule-based flips are reported: abstention, abstention-format violations, invalid citations, and missing citations. The rerun is not judged. It is reported for context only and is not part of the keep rule.
**Reporting:** Paired counts of questions that flipped each way, for false abstention and for judged correct, each with a Newcombe hybrid score interval (decision 22). Every rate is reported with raw counts and a 95% Wilson interval. Each target-subset question's outcome is listed by ID. The counts decide; intervals are reported only.
**Limitations:** The hypothesis and target subset come from failures on this same tuning split, so any measured gain is optimistic; the v1.0 held-out run is the unbiased check. Hosted generation is not bit-reproducible (decision 21), so a single flip may be noise; the noise control shows how many flips occur with no prompt change. One question is 2.8 points on 36 answerable and 17 points on 6 unanswerable.
**Amended (2026-12-16), error remedies:** Decision 24's denominators assume every question has an answer and every answer has a label, so the decision 24 report (`eval decision24`) refuses to decide while a generation error or a judge error without an owner label remains. Each has exactly one remedy. A generation error is fixed by `eval run --regenerate-errors <run_id>`, which regenerates only that run's errored question IDs, never a full rerun. It takes every setting from the recorded run and refuses if the current configuration or the retrieved chunks differ from it, if the run has no errors, once owner grading has started on the run, or once a judge run on the run exists. It keeps the original error rows beside the answers and records each regeneration (time, commit, IDs, IDs still errored) in the run's results. A judge error is fixed by `eval judge --resume <judge_run_id>`, which re-judges only the answers whose judgment is `judge_error`, with the same judge; the billed cost of each failed attempt stays in the run's cost totals.
**Outcome (2026-12-16):** The v0.2 prompt stays. The variant (`20261217T030247Z-relaxed-5fc72cb`) failed rule 2 and rule 3, and either failure alone decides it. Rule 2: 8/36 judged incorrect, against at most 4/36. The 5 new incorrect answers, all owner-labeled, are Q015, Q021, Q031, Q033, and Q034. Rule 3: 2/6 correct abstentions on unanswerable questions, against at least 5/6; the variant missed Q046, Q047, Q048, and Q050. Rule 1 passed (0/36 false abstentions), and so did rule 4 (1 question, Q021, with no citation). Of the 8 recovered answers, the owner labeled 1 correct, 2 partial, and 5 incorrect. The judge agreed on 7 of 8, disagreeing on Q015. In the target subset, only Q035 became correct. Judged correct moved from 23/36 to 24/36, +0.028 [−0.05, 0.11]. Neither generation errors nor judge errors occurred. Noise control (`20261217T032949Z-noise-5fc72cb`): the unchanged v0.2 prompt flipped rule-based outcomes on 4 questions (Q001 abstention; Q048 and Q050 correct abstention; Q050 format and citation; Q037 citation), so single-run differences of 1 to 2 questions are within noise. Judge run `20261217T040222Z-judge-29da311`; report `results/20261217T040408Z-decision24-29da311.json`; summary `results/v0.3-summary.md`.
**Status:** accepted

## 25. Frozen v1.0 configuration
**Decision:** Frozen on 2026-12-18, before any held-out run. v1.0 runs this configuration and no other.
- **Generation prompt:** `v02`, the default `SYSTEM_PROMPT` in `src/cite_and_seek/generation.py`, sha256 `1a906f90db28017675ffb9fca40aeea6e205831c4f62e991b300089b62346f5e`. Decision 24 rejected `v03-relaxed`, which is not used.
- **Generator:** OpenAI `gpt-5.4-mini-2026-03-17` through the Responses API (decision 21). Temperature 0, reasoning effort `none`, `max_output_tokens` 4096, `truncation` `disabled`, `store` false, SDK `openai==3.60.0`. The generation cost limit is $3.
- **Retrieval:** embedding model `sentence-transformers/all-MiniLM-L6-v2` (decision 4). Fixed-size chunks of about 200 MiniLM tokens with no overlap, applied to all file types (decision 6). In-memory numpy brute-force cosine search (decision 5). k = 5.
- **Judge:** `gemini-3.6-flash`, temperature 0, JSON-schema response. Its inputs are the question, `ground_truth_answer`, `expected_facts`, and the candidate (decision 14). `JUDGE_SYSTEM_PROMPT` in `src/cite_and_seek/eval/judge.py` has sha256 `d58bd6787a57e92db50e6c362c1a0901d65833012f003b076d01a6b111ab34d8`. The judge cost limit is $20.
- **Code:** the commit that records this decision. Every held-out run records its commit and refuses to run on a dirty tree.

These values are the ones recorded by the official v0.2 run `20261210T214118Z-run-c2c0cfb` and its judge `20261210T214242Z-judge-c2c0cfb`. On 2026-12-17 the current code was checked to produce the same two prompt hashes.
**Held-out run:** The held-out split (decision 17) runs exactly once with this configuration, with `--final`: retrieval, then generation, then the judge. A generation error or a judge error is remedied only as decision 24's amendment allows, by regenerating the errored IDs alone or by re-judging `judge_error` answers alone with the same judge; neither counts as a second run. Nothing changes after the held-out results are seen: no prompt, setting, threshold, or code change, and no rerun. The results are reported as they come out, beside the tuning-split results, with raw counts and 95% Wilson intervals. Each judge request is priced with the row in effect on its UTC date (decision 14), so a held-out judge run before 2027-01-01 is costed at the 2026 row; this affects cost only, not the configuration.
**Rationale:** A held-out split stays an unbiased estimate only if the configuration is fixed before it is seen and is not tuned afterward (L10). Recording every setting and both prompt hashes lets anyone check that the held-out run used exactly this configuration.
**Limitations:** The held-out split has 9 answerable and 2 unanswerable questions, so one question moves a rate by about 11 or 50 points. Hosted generation is not bit-reproducible (decision 21). The judge's calibration (decision 15) was measured on tuning-split RAG answers.
**Status:** accepted

## 26. v2.0 preregistration: agent vs frozen RAG v1.0
**Decision:** Preregistered (L11) on 2026-12-18. It is committed before any tuning-split run and before any live agent output has been seen, including dev-set smoke tests. The agent is specified in `docs/agent-contract.md`.
**Hypothesis:** An agentic loop with tool choice (`semantic_search`, `grep`, `read_file`) recovers failures that one-shot RAG v1.0 cannot, without adding wrong answers. There are two sub-claims, from the v1.0 failure taxonomy (`docs/RESULTS-v1.0.md`):
- **(a) `read_file` recovers chunk-boundary failures.** In these, the golden file was in the top 5, but the deciding code was in no retrieved chunk. They are Q009, Q033, and Q034 (`ALLOWED_TRANSITIONS`, `app/services/order_service.py:9`) and Q021 (`get_current_user`, defined at `app/auth_utils.py:45`).
- **(b) `grep` lets the agent answer absence questions,** which a fixed top-5 retrieval cannot establish: Q015.

These IDs and locations come from the owner's review of graded tuning answers. They are used only for reporting. They never enter the agent's instructions or any tunable setting.
**Arms:** Frozen RAG v1.0 (decision 25) against the agent. Both use the same model snapshot (`gpt-5.4-mini-2026-03-17`), temperature 0, the v02 citation and abstention rules, and the same judge (`gemini-3.6-flash`, decision 14 prompt). The only difference is one-shot retrieval against an agentic loop with tool choice. The agent-only settings that make the loop work are listed in contract section 1.
**Tuning target subset:** 11 questions.
- The 10 v1.0 tuning failures that were not answered from the right evidence:
  - Q003 and Q041 (retrieval miss; answered and judged incorrect).
  - Q001, Q011, and Q031 (ranked too low; abstained).
  - Q015, Q021, Q033, Q034, and Q035 (golden file in the top 5; abstained).
- Q009 (golden file in the top 5; judged incorrect), for sub-claim (a).
**Protocol:**
1. Development uses the dev set only (decision 7).
2. Then the tuning split (decision 17). There, the agent instructions may be revised at most twice, and each revision is logged with its diff and the tuning result that prompted it.
3. Then the freeze (decision 27).
4. Then one held-out run with `--final`, never repeated. Nothing changes after the held-out results are seen.

No tuning-split run happens before this decision is committed.
**Disclosure:** The v1.0 held-out results (the decision 25 run) were seen before this agent was designed. The agent is not tuned on held-out questions, and their content has not been inspected for this purpose.
**Terminal states** (contract section 7): abstain, validated answer, or halted. Only `abstain()` counts as an abstention.
- Runs halted for `budget`, `wallclock`, `policy_refusals`, `validation_failed_twice`, or `no_tool_call` count against the agent on answerable questions, and are not correct abstentions on unanswerable ones.
- Runs halted for `api_error` are infrastructure errors, not agent outcomes. The only remedy is regenerating those question IDs alone with identical configuration, as decision 24's amendment allows, never a full rerun. Their count is reported.
**Prose refusals:**
- **Rule:** a `propose_answer()` that states the evidence is insufficient never counts as correct or as a recovery. It is listed next to false abstentions.
- **Who identifies them:** the owner, by the same rule for both arms, after the freeze. The owner works on the held-out answers of both arms, shuffled together without arm labels, before seeing the agent arm's judge output, in their own terminal (the L7 exception).
- **Disclosure:** the RAG arm's held-out judge labels were already seen.
**Primary metric:** Judged correct on the 9 held-out answerable questions, paired against v1.0. The v1.0 baseline is 5/9: Q014, Q025, Q026, Q030, and Q045.
**Guards** (v1.0 held-out baselines from `docs/RESULTS-v1.0.md`):
- Judged incorrect must not rise by more than 1. The baseline is 2/9 (Q005, Q006), so the limit is 3/9.
- Correct abstentions on unanswerable questions must not fall by more than 1. The baseline is 2/2, so the floor is 1/2.
- Ledger-verified citation validity is reported.

**Verdict:** Three tiers on the held-out primary metric, against the baseline of 5/9:
- **Supported:** judged correct rises by at least 3 (to 8/9 or more), and both guards hold.
- **Inconclusive:** a rise of 1 or 2 with both guards holding. This is within the noise floor.
- **Not supported:** no rise, or either guard fails.

**Sub-claims:** (a) and (b) are assessed separately, by ID, on the final tuning run (the last one before the freeze). The result is labelled optimistic, because these IDs come from tuning failures. For each of Q009, Q021, Q033, and Q034 (a) and Q015 (b), two things are reported:
- whether the agent called `read_file` or `grep` on the deciding file;
- whether the owner's label is `correct`.

An ID that the agent abstained on or halted on has no owner label, and it counts as not recovered.
**Noise floor:** In decision 24's noise control, one rerun of the unchanged v02 prompt flipped rule-based outcomes on 4 tuning questions. Held-out differences of 1 to 2 questions are therefore within noise and are reported as such.
**Always reported:**
- Cost and latency, per question and per correct answer.
- Steps per question.
- Tool-choice counts by question.
- Halted counts by reason.
- For each sub-claim ID, whether the agent called `read_file` or `grep` on the deciding file.
**Owner check:** The owner grades agent answers blind with the existing calibration tool (decision 15). Agreement with the judge is reported separately.
- **Sample:** 15 answers from the last tuning run before the freeze, drawn with the decision 15 method:
  - The eligible answers are the answerable tuning questions whose agent run ended in a validated answer.
  - Their IDs are sorted, then shuffled with `random.Random(2026)`.
  - The owner grades in that order until 15 are labelled.
  - The sample is drawn before any judge output on that run is seen.
- **Sub-claim IDs:** added to the sample are any of Q009, Q015, Q021, Q033, and Q034 that ended in a validated answer and are not already in it.
- **Blinding:** all are graded before any judge output on that run is seen.
**Reporting:** Paired counts each way, with Newcombe hybrid score intervals (decision 22). Every rate is reported with raw counts and a 95% Wilson interval. The verdict uses counts only; intervals are reported only.
**Limitations:**
- 9 answerable and 2 unanswerable held-out questions, so no claim of significance is made.
- One grader.
- One codebase.
- The sub-claims and target subset come from failures on the tuning split, so any tuning gain is optimistic. The held-out run is the unbiased check.
- Hosted generation is not bit-reproducible (decision 21).
**Amended (2026-12-18), prose refusals and verdict tiers:** Added by the owner before any agent run on the tuning or held-out split. No text above is changed.
- **Prose refusals in both arms:** the prose-refusal rule applies to both arms when the paired comparison is computed. A prose refusal is never correct in either arm. The RAG baseline is recomputed under this rule from the owner's prose-refusal review. If the review flags none of the RAG answers judged correct, the recomputed baseline equals the stated 5/9.
- **Verdict tiers as paired gains:** the gain is the agent's judged-correct count minus the RAG arm's, on the 9 held-out answerable questions, both computed under the prose-refusal rule.
  - **Supported:** a gain of at least 3, and both guards hold.
  - **Inconclusive:** a gain of 1 or 2, and both guards hold.
  - **Not supported:** no gain, or either guard fails.
- **Reporting:** `eval compare-agent` reports both the stated baseline (5/9) and the recomputed baseline.
- **Q015 sub-claim measure:** for the absence question, report whether `grep` was called and how many times, since no single file holds an absence.
- **Incorrect guard:** counts the judge label `incorrect` only. Halted runs count as not correct in the primary metric and are reported by reason, but are not added to the guard, so a single failure is never counted twice.
**Note (2026-12-18), owner-check tool:** The owner check uses `eval agent-grade` rather than the decision 15 calibration tool (`eval calibrate grade`). Decision 26 requires sub-claim additions and a refusal once a judge run on the run exists, and that tool has neither. `eval agent-grade` reuses that tool's sampling function, label format, and display, so the method is unchanged. Agreement with the judge is reported separately for the random 15 and for the sub-claim additions.
**Revision log (2026-12-18), agent instructions revision 1 of at most 2:** Decided on agent behaviour only, from the tuning run's terminal states and tool-call counts. No agent run had been judged, and no judge output on any agent run had been seen.
- **Hashes:** `AGENT_INSTRUCTIONS` sha256, revision 0 `c22428b94885ab0311ad8b73909d56a4eab10d32be0d781a92bf800cf5915241`, revision 1 `90aa0414d1c50d0c0b3978f7e7908d9b455ffd376877d638241e74b10438f59e`.
- **Prompting result:** tuning run `20261218T223927Z-agent-84bea33` (revision 0; results committed in `32881b0`; not judged), aggregates and IDs only:
  - 42 questions: 29 validated answers, 10 abstentions, 3 halted.
  - Halted by reason: `validation_failed_twice` 3 (Q011, Q027, Q031); no other reason; 0 `api_error`.
  - 31 of 42 questions ended after a single `semantic_search`.
  - `grep` was called on 1 question (Q053, unanswerable); `read_file` on 6.
  - Q015 abstained without calling `grep`. Q021, Q033, and Q034 never called `read_file`.
  - Total cost $0.1180.
- **Diff:** one paragraph inserted between the tool descriptions and "Rules:"; nothing else in the instructions changed.

```diff
 You answer questions about the source code and documentation of an ecommerce API. You investigate the codebase with tools: semantic_search returns chunks of code and documentation, each with a file path and a line range; grep finds the lines that contain a literal string; read_file returns numbered lines of a file. You end your work by calling propose_answer or abstain.
 
+Investigation strategy: before proposing an answer, check that the lines you will cite contain everything the answer depends on. If the answer depends on a name defined elsewhere, such as a constant, mapping, enum, class or function, use grep to find where it is defined and read_file to read the definition. If the question asks whether something ever happens or exists, search the corpus with grep before concluding; an absence can only be concluded after a search finds nothing. Abstain only after these checks.
+
 Rules:
```
**Revision log (2026-12-18), agent instructions revision 2 of 2:** The final revision allowed; no further change to the agent instructions is permitted before the freeze (decision 27). Decided on agent behaviour only, from the tuning run's terminal states, tool-call counts, and validator verdict codes, and from the owner-run format diagnostic. No agent run had been judged, and no judge output on any agent run had been seen.
- **Hashes:** `AGENT_INSTRUCTIONS` sha256, revision 1 `90aa0414d1c50d0c0b3978f7e7908d9b455ffd376877d638241e74b10438f59e`, revision 2 `d774d48fb2e56d5880092fdca33d149542ef9f7d6909dab181189cf9b671e982`.
- **Prompting result:** tuning run `20261218T232107Z-agent-01402fc` (revision 1; results committed in `f2a4793`; not judged), aggregates and IDs only, compared with revision 0:
  - 42 questions: 25 validated answers, 7 abstentions, 10 halted.
  - Halted by reason: `validation_failed_twice` 10 (Q002, Q003, Q004, Q009, Q012, Q017, Q018, Q023, Q033, Q036); no other reason; 0 `api_error`.
  - Investigation increased: `grep` was called on 12 questions (revision 0: 1), `read_file` on 14 (revision 0: 6), and 22 of 42 questions ended after a single `semantic_search` (revision 0: 31).
  - Validator verdict codes: 25 `format`, 1 `not_read`. The owner-run diagnostic re-ran the four format checks (bad list item, missing content, bad range, mismatch) on the recorded `propose_answer` arguments: all 25 `format` failures were a mismatch between the bracketed citations in the answer text and the citations list. No other check failed and none were unexplained.
  - Q015 failed validation with `not_read`, then passed on its next proposal.
  - Correct abstentions on unanswerable questions: 5/6.
  - Total cost $0.1710.
- **Diff:** one sentence pair appended to rule 2; nothing else in the instructions changed. It names no question IDs, files, or code identifiers.

```diff
-2. Cite every factual claim with the chunk or lines that support it, in the form [path:start-end], using a path and a line range exactly as semantic_search or read_file returned them. Cite only evidence you used. Pass the same citations, without brackets, as the citations argument of propose_answer.
+2. Cite every factual claim with the chunk or lines that support it, in the form [path:start-end], using a path and a line range exactly as semantic_search or read_file returned them. Cite only evidence you used. Pass the same citations, without brackets, as the citations argument of propose_answer. The citations list must contain exactly the same citations as the bracketed citations in the answer text, with identical paths and line ranges: every [path:start-end] in the answer appears in the list, and every entry in the list appears in the answer. Write the answer first, then copy each bracketed citation from it into the list.
```
**Status:** accepted

## 27. Frozen v2.0 agent configuration
**Decision:** Frozen on 2026-12-18, before any agent run on the held-out split. Decided on agent behaviour only: terminal states, tool-call counts, and validator verdict codes from the tuning runs. No agent run has been judged, and no judge output on any agent run has been seen. The v2.0 held-out run uses this configuration and no other.
- **Agent instructions:** revision 2 of 2 (decision 26 revision log), `AGENT_INSTRUCTIONS` in `src/cite_and_seek/agent/loop.py`, sha256 `d774d48fb2e56d5880092fdca33d149542ef9f7d6909dab181189cf9b671e982`. The rules restate the v02 rules for tools (v02 `SYSTEM_PROMPT` sha256 `1a906f90db28017675ffb9fca40aeea6e205831c4f62e991b300089b62346f5e`). Tool schemas sha256 `3c76bc7be9c91beea2de8f773c0f986628ac972e4d0c05bc8edd9a5821ba01f9`.
- **Model:** OpenAI `gpt-5.4-mini-2026-03-17` through the Responses API (decision 21). Temperature 0, reasoning effort `none`, `max_output_tokens` 4096, `truncation` `disabled`, `store` false, SDK `openai==3.60.0`. `tool_choice` `required`, `parallel_tool_calls` false, final turn form `allowed_tools`.
- **Tools:** `semantic_search`, `grep`, `read_file`, `propose_answer`, `abstain`. `semantic_search` uses the frozen v1.0 retrieval (decision 25: `all-MiniLM-L6-v2`, about 200-token chunks, numpy brute-force cosine) with k = 5. `grep` is case-insensitive literal search, with at most 20 hits and a 200-character pattern cap. `read_file` returns at most 200 lines per call. The policy halts after 3 refusals. The embedding model loads offline (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`).
- **Budget:** 8 counted tool calls per question (investigation tools and refused calls count; `propose_answer` and `abstain` do not), then one final turn restricted to `propose_answer` or `abstain`. At most 2 failed validations per question. $0.50 per question, a $25 run limit checked before any question, and 120 s of wall clock per question.
- **Judge:** `gemini-3.6-flash`, temperature 0, `JUDGE_SYSTEM_PROMPT` sha256 `d58bd6787a57e92db50e6c362c1a0901d65833012f003b076d01a6b111ab34d8` (decision 14), with a $20 judge cost limit. It is the same judge as the RAG arm (decision 25).
- **Code:** the commit that records this decision. Its agent code is unchanged since `f0ccee1` (revision 2). Every held-out run records its commit and refuses to run on a dirty tree.
- **Final tuning run:** `20261218T233924Z-agent-f0ccee1` (results in `4c6cfa3`, not judged). It is the last tuning run before the freeze, so decision 26's sub-claim assessment and owner-check sample use it.

**Rationale:** Revision 2 removed every halt (10 to 0; 0 validation failures, against revision 1's 25 `format` failures, all mismatches) and kept revision 1's investigation: `grep` on 12 questions and `read_file` on 13 (revision 1: 12 and 14). Revision 0 was rejected because 31 of 42 questions ended after a single `semantic_search`, so it would barely differ from one-shot RAG and would not test agentic retrieval.

| Tuning split, 42 questions | Revision 0 | Revision 1 | Revision 2 |
|---|---|---|---|
| Validated / abstained / halted | 29 / 10 / 3 | 25 / 7 / 10 | 35 / 7 / 0 |
| Ended after a single `semantic_search` | 31 | 22 | 25 |
| Questions calling `grep` / `read_file` | 1 / 6 | 12 / 14 | 12 / 13 |
| Correct abstentions (unanswerable) | 6/6 | 5/6 | 4/6 |
| Total cost | $0.1180 | $0.1710 | $0.1467 |

**Named risk:** correct abstentions on unanswerable tuning questions fell 6/6, 5/6, 4/6 across revisions 0, 1, and 2. Q050 was missed from revision 1, and Q047 also from revision 2. The premortem (`docs/packet/06-premortem.md`) predicted this failure: extra searching leads the agent to answer questions it should abstain on. Two tuning questions are within the decision 24 noise floor, and Q050 flipped there with no prompt change. The trend is still recorded, not explained away. Decision 26's held-out guard decides whether it matters: correct abstentions must not fall below 1/2.
**Noted:**
- Q021 never called `read_file` in any revision, so the tuning runs give no `read_file` evidence for it under sub-claim (a).
- Q015 abstained in revision 2 after 1 `grep` call. Under decision 26 it has no owner label and counts as not recovered.

**Held-out run:** the held-out split (decision 17) runs exactly once with this configuration, with `--final`, never repeated. An `api_error` halt is remedied only by regenerating those question IDs alone with identical configuration (decision 26). A judge error is remedied only by re-judging `judge_error` answers alone with the same judge (decision 24 amendment). Neither counts as a second run. Nothing changes after the held-out results are seen: no instruction, setting, limit, or code change, and no rerun. Before the run, the owner runs the leakage check (decision 1, 2026-12-18 amendment).
**Limitations:** the same as decision 26. 9 answerable and 2 unanswerable held-out questions, one grader, and one codebase. Hosted generation is not bit-reproducible (decision 21). The revisions were chosen on tuning-split behaviour, so tuning results are optimistic.
**Amended (2026-12-18), held-out gate:** The `--final` refusal in `eval run --system agent` (`agent_run.py`, written before the freeze) is replaced by a once-only check, after the freeze and before any held-out agent run or output. The agent's code, instructions (sha256 `d774d48fb2e56d5880092fdca33d149542ef9f7d6909dab181189cf9b671e982`), settings, limits, retrieval, and judge are unchanged. The held-out run records the commit of that change, and on that commit `git diff 1c7b510` touches only `src/cite_and_seek/eval/agent_run.py` and its tests, apart from committed results and docs.
**Status:** accepted

## 28. Post-hoc owner check of the held-out agent recoveries
**Decision:** Recorded on 2026-12-20. An external review on 2026-12-20 noted that the decision 26 verdict rests on unchecked judge labels for exactly the three agent-only recoveries: Q005, Q006, and Q028. The owner therefore grades those three held-out agent answers, from run `20261219T002209Z-agent-ab1b8f3`.
- **Not blind:** the owner already knows that the judge labelled all three `correct`.
- **Verdict unchanged:** the check does not change the decision 26 verdict, which stands as preregistered. The check is reported beside the verdict.
- **Reporting:** RESULTS states the gain under owner labels: the agent's judged-correct count with the owner's label replacing the judge's on these three, minus the RAG arm's 5. Decision 26's tiers apply to that gain:
  - +3 (all three `correct`): the owner agrees with the verdict.
  - +1 or +2: the verdict would be inconclusive under owner labels.
  - 0: the verdict would be not supported under owner labels.
- **Labels:** `correct`, `partial`, or `incorrect`, by the same standard as decision 15. They are recorded in `results/v2.0-heldout-owner-check.md`, with IDs, labels, and one-line reasons only.
- **No rerun:** the agent is frozen (decision 27). Nothing is rerun or changed.

**Rationale:** The verdict's +3 gain is exactly the agent-only recoveries, and the agent's held-out judge labels have no owner check (`docs/RESULTS-v2.0.md`, section 9). An owner check of those three answers shows whether the gain depends on judge error. It is reported separately because it is not blind and was not preregistered.
**Status:** accepted

## Leakage controls
Each control lists its status and the point where it is implemented.

| ID | Control | Implemented at | Status |
|---|---|---|---|
| L1 | The loader indexes only files under `corpus/` and raises an error on any other path. | Commit C | accepted |
| L2 | Incident stripping per amended decision 2. | Commit A | accepted |
| L3 | Leave-one-out incident scoring per decision 11. | v0.2 | accepted |
| L4 | After the strip script runs, add a Read deny on `/evaluation/synthetic_incidents/**` in the same commit. | Commit A | accepted |
| L5 | Read and Edit deny on `/evaluation/README.md`. The owner fixes its counts by hand. | Commit 0 | accepted |
| L6 | Deny rules block `git show`, `git cat-file`, and `git grep`. Golden and incident originals are never accessed through scripts, git, or any other route except the v0.2 grader, the Commit A strip script, and the owner-run leakage check (decision 1, 2026-12-18 amendment). | Commit 0 | accepted |
| L7 | Grader terminal output shows aggregates and question IDs only; per-question detail goes to `reports/`, which is gitignored. | v0.2 | accepted |
| L8 | The pipeline interface accepts `question: str` only. | Commit E / v0.2 | accepted |
| L9 | Few-shot examples in any prompt come only from the dev set. | generation | accepted |
| L10 | Fixed-seed stratified 80/20 split of golden IDs into a tuning split and a held-out split, IDs only. v0.3 to v0.5 use the tuning split only; the held-out split runs once at v1.0. | v0.2, before any tuning | accepted |
| L11 | Each experiment's variants and target metric are preregistered in this file before running; every run is logged. | v0.3 onward | accepted |
| L12 | The grader reports each dev query's maximum embedding similarity to any golden question, scores only. | v0.2 | accepted |
| L13 | Closed-book baseline: the generation LLM answers golden questions with no retrieval; RAG gain is reported relative to it. Corrected by decision 22: RAG gain is reported against the knowledge variant; the abstention variant is reported as abstention discipline. | v0.2 | accepted |
| L14 | Read deny on `/reports/**`. Per-question reports contain golden questions, answers, and judge reasons, so the agent cannot read them. | v0.2 Commit A | accepted |
| L15 | Only aggregate metrics and run configuration are committed, to `results/`: no question text, answers, or judge reasons, and question IDs only where needed. | v0.2 | accepted |
