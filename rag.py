"""
rag.py — RAG Pipeline
Runs on every user query at runtime.

Steps:
  1. Embed the user's question (same model as ingestion)
  2. Search FAISS for the top-K most similar book chunks
  3. Build a prompt that includes those chunks + the question

This file has NO knowledge of the LLM or Flask — it only does retrieval.
"""

import json
import os

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

# ─── Config ──────────────────────────────────────────────────────────────────
EMBED_MODEL = "all-MiniLM-L6-v2"
INDEX_DIR   = "index/"
TOP_K       = 5   # How many chunks to retrieve (more = more context, slower)
# ─────────────────────────────────────────────────────────────────────────────

# Load once at module import time (not per-request — that would be very slow)
print("Loading embedding model…")
_model = SentenceTransformer(EMBED_MODEL)

print("Loading FAISS index…")
_index = faiss.read_index(os.path.join(INDEX_DIR, "index.faiss"))

print("Loading chunks…")
with open(os.path.join(INDEX_DIR, "chunks.json"), encoding="utf-8") as f:
    _chunks = json.load(f)

print(f"✓ RAG ready — {_index.ntotal} vectors loaded")


def retrieve(query: str, top_k: int = TOP_K) -> list[dict]:
    """
    Embed the query and return the top_k most relevant book chunks.
    Returns list of {chunk_id, heading, text, score} dicts.
    """
    vec = _model.encode([query], convert_to_numpy=True)
    faiss.normalize_L2(vec)

    scores, indices = _index.search(vec, top_k)

    results = []
    for score, idx in zip(scores[0], indices[0]):
        if idx == -1:
            continue   # FAISS returns -1 when fewer results exist than top_k
        chunk = _chunks[idx].copy()
        chunk["score"] = float(score)
        results.append(chunk)

    return results


def build_prompt(query: str, language: str, top_k: int = TOP_K) -> str:
    """
    Retrieve relevant chunks and assemble the final LLM prompt.
    The LLM reads this and generates the answer.
    """
    chunks = retrieve(query, top_k)

    # Format retrieved passages
    passages = "\n\n".join(
        f"[Section: {c['heading']}]\n{c['text']}"
        for c in chunks
    )

    prompt = f"""You are a helpful assistant for the Climate Academy educational book.
Answer ONLY using the book passages provided below.
If the answer is not in the passages, say: "I could not find that in the Climate Academy book."
Reply in {language}.

--- BOOK PASSAGES ---
{passages}
--- END OF PASSAGES ---

User question: {query}

Answer:"""

    return prompt

