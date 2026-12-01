"""Reranking with a cross-encoder (bge-reranker-v2-m3), run locally.

Search models (embeddings) read the question and each chunk separately, then compare two lists
of numbers: fast, so they can scan everything, but approximate. A cross-encoder reads the
question and one chunk *together* and outputs one relevance score: much more precise, but too
slow for the whole corpus. So we use it only on the top 20 candidates from hybrid search and
keep the best 5. It is multilingual, so a French question and a Dutch chunk are judged directly.
"""

from functools import lru_cache

from src.chunk import embedding_text

MODEL_NAME = "BAAI/bge-reranker-v2-m3"


@lru_cache
def _model():
    from sentence_transformers import CrossEncoder
    return CrossEncoder(MODEL_NAME, device="cpu", max_length=512)


def rerank(question: str, chunks: list[dict], top_k: int) -> list[dict]:
    """Score every (question, chunk) pair and return the top_k chunks, best first."""
    if not chunks:
        return []
    pairs = [(question, embedding_text(c["title"], c["text"], c.get("context"))) for c in chunks]
    scores = _model().predict(pairs, batch_size=8, show_progress_bar=False)
    for c, s in zip(chunks, scores):
        c["rerank_score"] = float(s)
    return sorted(chunks, key=lambda c: c["rerank_score"], reverse=True)[:top_k]
