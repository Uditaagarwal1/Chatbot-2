"""One-time ingestion script for building FAISS index files from an HTML source."""

import argparse
import json
import os
from pathlib import Path

import faiss
from bs4 import BeautifulSoup
from sentence_transformers import SentenceTransformer

EMBED_MODEL = "all-MiniLM-L6-v2"
CHUNK_SIZE = 500
CHUNK_OVERLAP = 50


def load_html_book(html_path: str) -> list[dict]:
    with open(html_path, "r", encoding="utf-8") as f:
        soup = BeautifulSoup(f, "html.parser")

    sections = []
    current_heading = "Introduction"
    current_text = []

    for tag in soup.find_all(["h1", "h2", "h3", "p", "li", "blockquote"]):
        if tag.name in ("h1", "h2", "h3"):
            if current_text:
                sections.append({"heading": current_heading, "text": " ".join(current_text).strip()})
            current_heading = tag.get_text(strip=True)
            current_text = []
        else:
            text = tag.get_text(strip=True)
            if text:
                current_text.append(text)

    if current_text:
        sections.append({"heading": current_heading, "text": " ".join(current_text).strip()})

    print(f"Parsed {len(sections)} sections")
    return sections


def chunk_sections(sections: list[dict], chunk_size: int, overlap: int) -> list[dict]:
    chunks = []
    chunk_id = 0

    for section in sections:
        words = section["text"].split()
        if not words:
            continue

        step = max(chunk_size - overlap, 1)
        for i in range(0, len(words), step):
            window = words[i : i + chunk_size]
            chunks.append({"chunk_id": chunk_id, "heading": section["heading"], "text": " ".join(window)})
            chunk_id += 1

    print(f"Created {len(chunks)} chunks")
    return chunks


def build_index(chunks: list[dict], out_dir: str):
    print(f"Loading embedding model: {EMBED_MODEL}")
    model = SentenceTransformer(EMBED_MODEL)

    texts = [c["text"] for c in chunks]
    print(f"Embedding {len(texts)} chunks")
    embeddings = model.encode(texts, show_progress_bar=True, convert_to_numpy=True)

    faiss.normalize_L2(embeddings)

    dim = embeddings.shape[1]
    index = faiss.IndexFlatIP(dim)
    index.add(embeddings)

    Path(out_dir).mkdir(parents=True, exist_ok=True)
    faiss.write_index(index, os.path.join(out_dir, "index.faiss"))
    with open(os.path.join(out_dir, "chunks.json"), "w", encoding="utf-8") as f:
        json.dump(chunks, f, ensure_ascii=False, indent=2)

    print(f"Saved index and chunks to {out_dir}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--html", required=True, help="Path to source HTML")
    parser.add_argument("--out", default="index/", help="Output folder for index files")
    args = parser.parse_args()

    sections = load_html_book(args.html)
    chunks = chunk_sections(sections, CHUNK_SIZE, CHUNK_OVERLAP)
    build_index(chunks, args.out)
    print("Ingestion complete")


if __name__ == "__main__":
    main()
