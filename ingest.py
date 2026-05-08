"""
ingest.py — ONE-TIME SETUP
Reads your Climate Academy HTML book, splits it into chunks,
creates vector embeddings, and saves them to disk.

Run once:  python ingest.py --html climate_academy.html --out index/

HTML NOTE: Unlike PDFs, HTML books have clean tag-based structure.
           We strip tags and split on <h1>/<h2>/<h3> headings naturally.
"""

import argparse
import json
import os
import re
from pathlib import Path

# pip install sentence-transformers faiss-cpu beautifulsoup4
from bs4 import BeautifulSoup
from sentence_transformers import SentenceTransformer
import faiss
import numpy as np


# ─── Config ──────────────────────────────────────────────────────────────────
EMBED_MODEL  = "all-MiniLM-L6-v2"   # Free, runs on CPU, 384-dim vectors
CHUNK_SIZE   = 500                    # tokens per chunk (approx words × 1.3)
CHUNK_OVERLAP = 50                    # overlap to avoid losing context at edges
# ─────────────────────────────────────────────────────────────────────────────


def load_html_book(html_path: str) -> list[dict]:
    """
    Parse the HTML book into sections.
    Returns list of {heading, text} dicts.

    HTML advantage over PDF: headings (<h1>-<h3>) give us
    natural chapter/section boundaries — no guesswork needed.
    """
    with open(html_path, "r", encoding="utf-8") as f:
        soup = BeautifulSoup(f, "html.parser")

    sections = []
    current_heading = "Introduction"
    current_text = []

    for tag in soup.find_all(["h1", "h2", "h3", "p", "li", "blockquote"]):
        if tag.name in ("h1", "h2", "h3"):
            # Save previous section
            if current_text:
                sections.append({
                    "heading": current_heading,
                    "text": " ".join(current_text).strip()
                })
            current_heading = tag.get_text(strip=True)
            current_text = []
        else:
            text = tag.get_text(strip=True)
            if text:
                current_text.append(text)

    # Don't forget the last section
    if current_text:
        sections.append({
            "heading": current_heading,
            "text": " ".join(current_text).strip()
        })

    print(f"✓ Parsed {len(sections)} sections from HTML book")
    return sections


def chunk_sections(sections: list[dict], chunk_size: int, overlap: int) -> list[dict]:
    """
    Split each section into overlapping chunks.
    Returns list of {chunk_id, heading, text} dicts.
    """
    chunks = []
    chunk_id = 0

    for section in sections:
        words = section["text"].split()
        if not words:
            continue

        step = chunk_size - overlap
        for i in range(0, len(words), step):
            window = words[i : i + chunk_size]
            chunk_text = " ".join(window)
            chunks.append({
                "chunk_id": chunk_id,
                "heading":  section["heading"],
                "text":     chunk_text,
            })
            chunk_id += 1

    print(f"✓ Created {len(chunks)} overlapping chunks")
    return chunks


def build_index(chunks: list[dict], out_dir: str):
    """
    Embed every chunk with sentence-transformers (free, local, no API key).
    Save FAISS index + raw chunks to disk.
    """
    print(f"⏳ Loading embedding model: {EMBED_MODEL}")
    model = SentenceTransformer(EMBED_MODEL)

    texts = [c["text"] for c in chunks]
    print(f"⏳ Embedding {len(texts)} chunks… (this takes ~1 min on CPU)")
    embeddings = model.encode(texts, show_progress_bar=True, convert_to_numpy=True)

    # Normalise for cosine similarity
    faiss.normalize_L2(embeddings)

    # Build flat (exact) index — fine for books up to ~10,000 chunks
    dim = embeddings.shape[1]  # 384 for all-MiniLM-L6-v2
    index = faiss.IndexFlatIP(dim)  # Inner Product = cosine after normalisation
    index.add(embeddings)

    # Save
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    faiss.write_index(index, os.path.join(out_dir, "index.faiss"))
    with open(os.path.join(out_dir, "chunks.json"), "w", encoding="utf-8") as f:
        json.dump(chunks, f, ensure_ascii=False, indent=2)

    print(f"✓ Saved index to {out_dir}/index.faiss  ({len(chunks)} vectors, dim={dim})")
    print(f"✓ Saved chunks to {out_dir}/chunks.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--html", required=True, help="Path to climate_academy.html")
    parser.add_argument("--out",  default="index/", help="Output folder for index files")
    args = parser.parse_args()

    sections = load_html_book(args.html)
    chunks   = chunk_sections(sections, CHUNK_SIZE, CHUNK_OVERLAP)
    build_index(chunks, args.out)
    print("\n🎉 Ingestion complete! Run the Flask app next.")
