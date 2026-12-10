"""Measure the inputs of the num_ctx sizing rule (decision 20) from the prompt template and corpus.

Reads only the prompt template and corpus/, never golden questions. Counts are in
the pinned Ollama model's own tokens. Prints the measured values and the num_ctx
they give, and exits 1 if they differ from the constants in generation.py, so a
changed prompt or corpus cannot leave a stale num_ctx unnoticed.
"""

import sys
from pathlib import Path
from types import SimpleNamespace

from cite_and_seek.corpus import load_corpus, load_tokenizer
from cite_and_seek.generation import (FIXED_PROMPT_TOKENS, OLLAMA_NUM_CTX, SIZING_K, SYSTEM_PROMPT,
                                      TOP_K_CHUNK_TOKENS, OllamaGenerator, build_user_message,
                                      size_num_ctx)

CORPUS_ROOT = Path(__file__).resolve().parent.parent / "corpus"


def main() -> None:
    generator = OllamaGenerator()
    # The RAG prompt with no chunks and an empty question: system prompt, chat template, wrappers.
    # The closed-book prompt is shorter, so this bounds both.
    fixed = generator.count_prompt_tokens(SYSTEM_PROMPT, build_user_message("", []))
    chunks = load_corpus(CORPUS_ROOT, load_tokenizer())
    # Each chunk's cost: the same prompt with that one chunk, minus the fixed part.
    costs = sorted((generator.count_prompt_tokens(
        SYSTEM_PROMPT, build_user_message("", [SimpleNamespace(chunk=c)])) - fixed
        for c in chunks), reverse=True)
    top_k = sum(costs[:SIZING_K])
    num_ctx = size_num_ctx(fixed, top_k)
    print(f"chunks: {len(costs)}; largest chunk costs: {costs[:SIZING_K]}")
    print(f"FIXED_PROMPT_TOKENS = {fixed}  (configured {FIXED_PROMPT_TOKENS})")
    print(f"TOP_K_CHUNK_TOKENS = {top_k}  (k={SIZING_K}; configured {TOP_K_CHUNK_TOKENS})")
    print(f"num_ctx = {num_ctx}  (configured {OLLAMA_NUM_CTX})")
    if (fixed, top_k) != (FIXED_PROMPT_TOKENS, TOP_K_CHUNK_TOKENS):
        sys.exit("configured sizing constants are stale; update generation.py")


if __name__ == "__main__":
    main()
