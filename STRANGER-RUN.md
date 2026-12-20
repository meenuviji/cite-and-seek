# Stranger run: following the README without help

**Who:** Sreevarshan Sathiyamurthy, a friend who did not help build the project. He is named with his permission.
**Date:** 2026-12-20.
**Machine:** macOS 26.6.2.

## How it was run

He ran the project on his own from `README.md` and reported back by message. I did not watch live, so everything under "What he reported" is his report. Label: human observation (his report, relayed by me), 2026-12-20.

## What he reported

- He cloned the repository at commit `da90e28` ("README rewrite: agent v2.0, results, stranger-ready setup").
- uv was already installed from another project.
- git did not ask him to install the Command Line Tools.
- The run took about 10 minutes.
- He reread the `scripts/fetch_model.py` step to understand what it was downloading.
- Afterwards he skimmed the Results and Known limitations sections.

His summary of the project, in his words: "It's an agent that answers questions about a codebase with citations, compared against a simpler RAG baseline to show the agent does better."

## Where he got stuck

Nowhere that he reported. His one hesitation was the `scripts/fetch_model.py` step.

## Not reported, so not claimed

- **The test result:** he did not report whether he saw `477 passed`.
- **The `fetch_model.py` output:** he did not report it.
- **The optional agent step:** he did not report whether he tried it with his own OpenAI key.

**Not tested by a stranger:** the uv install step, because uv was already installed.

The evidence that the full sequence passes from an empty model cache is my own fresh-clone test, in `docs/packet/evidence/fresh-clone.md`.

## What I learned

His summary ("to show the agent does better") is stronger than the evidence. The gain was supported by a preregistered counting rule on 9 questions, and its paired interval includes zero (`docs/RESULTS-v2.0.md`, section 2). A careful reader who skimmed came away with a stronger claim than the README supports, so the caveat had to move into the README's first sentence.

## What I changed

Two edits to `README.md`, in commit `f46e4d4`:
- **Opening sentence:** it now gives the held-out result (8 of 9 vs 5 of 9) and, in the same sentence, says the sample is too small to show that the agent is better in general, because the paired interval includes zero.
- **`fetch_model.py` step in "How to run":** it now says the step downloads the ~90 MB embedding model once and checks that it is the exact version the evaluation used.
