# Cite & Seek: v1.0 Results

Every number cites a file in `results/` or the owner review; see Sources. Proportions are count/n = rate [95% Wilson]. One question is 2.8 points on 36 answerable questions, 11 points on 9, 17 points on 6 unanswerable, and 50 points on 2.

## Setup
A RAG system over the MIT-licensed Franklindot04/ecommerce-api codebase. The corpus is source code, docs, and stripped incident reports. The golden set has 53 questions (45 answerable, 8 unanswerable) and was frozen at `v0.0`. It is split with seed 2026 into a tuning split (36 answerable, 6 unanswerable) and a held-out split (9 answerable, 2 unanswerable) (decision 17). Retrieval is dense: `all-MiniLM-L6-v2`, 200-token chunks, numpy brute-force cosine, k = 5. The generator is `gpt-5.4-mini-2026-03-17`; the judge is `gemini-3.6-flash` [1].

## v0.2 baseline (tuning split)
| Metric | Result | Source |
|---|---|---|
| Judged correct (answerable) | 23/36 = 0.639 [0.48, 0.78] | [2] |
| False abstentions | 8/36 = 0.222 [0.12, 0.38] | [1] |
| Correct abstentions (unanswerable) | 6/6 = 1.000 [0.61, 1.00] | [1] |
| hit@1 / hit@5 / hit@10 | 9/36 / 31/36 / 34/36 | [3] |
| Closed-book, knowledge variant: judged correct (uncalibrated) | 7/36 = 0.194 [0.10, 0.35] | [4] |

The judge's RAG correctness labels agreed with the owner's on 15 of 15 answers (decision 15) [5].

## v0.3: abstention-prompt variant, rejected (decision 24)
The relaxed abstention criterion failed **rules 2 and 3** [6]:
- False abstentions fell to **0/36** (rule 1, passed).
- Judged incorrect rose to **8/36**, against at most 4/36 (rule 2, failed).
- Correct abstentions on unanswerable questions fell to **2/6**, against at least 5/6 (rule 3, failed).

The owner labeled the 8 answers recovered from v0.2 abstentions: 1 correct, 2 partial, and 5 incorrect [6]. That includes 4 incorrect of the 5 questions whose golden file was in the top 5 [6]. Most v0.2 abstentions were therefore warranted, even where the golden file was retrieved. Judged correct moved from 23/36 to 24/36, +0.028 [−0.05, 0.11] [6].

Five of the 8 recovered answers were refusals written in prose without the `ABSTAIN:` marker: Q015, Q021, Q031, Q033, Q034 (owner review, 2026-12-18). The other 3 were real answers: Q001 and Q011 partial, Q035 correct. The 0/36 false abstentions therefore partly reflects the marker check, not real recovery.

**Noise control:** rerun on the same split, the unchanged v0.2 prompt flipped rule-based outcomes on 4 questions [7]. Single-run differences of 1 to 2 questions are within noise.

## Frozen v1.0 configuration
Decision 25 (`docs/decisions.md`) freezes the configuration of the official v0.2 run [1]:
- The `v02` prompt, sha256 `1a906f90…`.
- Generator `gpt-5.4-mini-2026-03-17`, temperature 0, reasoning effort `none`.
- `all-MiniLM-L6-v2`, about 200-token chunks, k = 5.
- Judge `gemini-3.6-flash`, prompt sha256 `d58bd678…`.

It was committed before the held-out run, which ran once on commit `b3194e0` [8].

## Held-out beside tuning
| Metric | Tuning | Held-out |
|---|---|---|
| Judged correct (answerable) | 23/36 = 0.639 [0.48, 0.78] [2] | **5/9 = 0.556 [0.27, 0.81]** [9] |
| Correct or partial | 25/36 = 0.694 [0.53, 0.82] [2] | 6/9 = 0.667 [0.35, 0.88] [9] |
| False abstentions | 8/36 = 0.222 [0.12, 0.38] [1] | 1/9 = 0.111 [0.02, 0.43] [8] |
| Correct abstentions | 6/6 = 1.000 [0.61, 1.00] [1] | 2/2 = 1.000 [0.34, 1.00] [8] |
| Format violations (of abstentions) | 0/14 [1] | 0/3 [8] |
| Citation validity | 46/46 [1] | 15/15 [8] |
| hit@5 | 31/36 = 0.861 [0.71, 0.94] [3] | 7/9 = 0.778 [0.45, 0.94] [10] |

Held-out outcomes [9]:
- Correct: Q014, Q025, Q026, Q030, Q045.
- Partial: Q028.
- Incorrect: Q005, Q006.
- Abstained: Q024.

**Every held-out interval overlaps its tuning interval.** With 11 held-out questions (9 answerable, 2 unanswerable), this run cannot show a difference from tuning in either direction.

## Failure taxonomy: frozen v1.0 configuration (decision 25), tuning and held-out splits
The categories are mutually exclusive and applied in the order listed, so retrieval categories come first. The failures are the answerable questions not judged correct: 13 on tuning and 4 on held-out. No unanswerable question failed on either split.

| Category | Definition | Tuning [3], [2] | Held-out [10], [9] |
|---|---|---|---|
| Retrieval miss | no golden file in the top 10 | 2: Q003, Q041 | 2: Q005, Q006 |
| Ranked too low | in the top 10 but not the top 5 | 3: Q001, Q011, Q031 (all abstained) | 0 |
| Over-abstention | in the top 5, and abstained | 5: Q015, Q021, Q033, Q034, Q035 | 1: Q024 |
| Wrong answer | in the top 5, judged incorrect | 1: Q009 | 0 |
| Partial | in the top 5, judged partial | 2: Q018, Q044 | 1: Q028 |

On the tuning split, four failures are chunk-boundary failures, where the right file was retrieved but the wrong chunk: the golden file was in the top 5, but the deciding code was in no retrieved chunk. These are Q009, Q033, and Q034 (`ALLOWED_TRANSITIONS` in `app/services/order_service.py`) and Q021 (the JWT payload handling in `get_current_user`, `app/auth_utils.py`) (owner review, 2026-12-18). Q015 asks the system to prove an absence (that no notification is sent), which a fixed top-5 retrieval cannot establish.

**Limits:** 11 held-out questions (9 answerable, 2 unanswerable); one owner-grader; the judge was calibrated on tuning-split RAG answers only (decision 15); hosted generation is not bit-reproducible (decision 21); the golden set is public.

## Sources
[1] `20261210T214118Z-run-c2c0cfb.json`. [2] `20261210T214242Z-judge-c2c0cfb.json`. [3] `20261210T214531Z-retrieval-c2c0cfb.json`. [4] `20261210T220457Z-judge-bb0c921.json`. [5] `20261215T023850Z-calibration-8139f26.json`. [6] `20261217T040408Z-decision24-29da311.json`. [7] `20261217T032949Z-noise-5fc72cb.json`. [8] `20261218T170543Z-run-b3194e0.json`. [9] `20261218T194058Z-judge-b3194e0.json`. [10] `20261218T170531Z-retrieval-b3194e0.json`. Owner review (2026-12-18): the owner's reading of graded tuning-split answers in their own terminal (the L7 exception); not a `results/` file.
