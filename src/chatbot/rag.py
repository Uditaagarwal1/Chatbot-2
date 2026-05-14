import json
from functools import lru_cache

import faiss
from sentence_transformers import SentenceTransformer

from .config import Settings


class RagService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._model = SentenceTransformer(settings.embed_model)
        self._index = faiss.read_index(str(settings.index_dir / "index.faiss"))
        with (settings.index_dir / "chunks.json").open(encoding="utf-8") as f:
            self._chunks = json.load(f)

    def retrieve(self, query: str, top_k: int | None = None) -> list[dict]:
        limit = top_k or self.settings.top_k
        vec = self._model.encode([query], convert_to_numpy=True)
        faiss.normalize_L2(vec)
        scores, indices = self._index.search(vec, limit)

        results = []
        for score, idx in zip(scores[0], indices[0]):
            if idx == -1:
                continue
            chunk = self._chunks[idx].copy()
            chunk["score"] = float(score)
            results.append(chunk)
        return results

    def build_prompt(self, query: str, language: str) -> str:
        chunks = self.retrieve(query)
        passages = "\n\n".join(f"[Section: {c['heading']}]\n{c['text']}" for c in chunks)

        return f"""You are the Climate Academy study assistant.
Use the provided book passages as your primary source and answer in clear student-friendly language.

Rules:
1. Ground your answer in the passages and do not invent facts.
2. If passages are partial, give the best supported answer and state what is uncertain.
3. If the answer is truly missing, say: \"I could not find that in the Climate Academy book.\" and ask one short follow-up question.
4. Keep the response concise but meaningful (4-8 sentences for normal questions).
5. Reply in {language}.

--- BOOK PASSAGES ---
{passages}
--- END OF PASSAGES ---

User question: {query}

Answer with:
- Short direct answer
- 2-4 key points
- Optional one-line clarification if needed
"""


@lru_cache(maxsize=1)
def get_rag_service(settings: Settings) -> RagService:
    return RagService(settings)
