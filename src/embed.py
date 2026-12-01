"""Embeddings with BGE-M3, run locally on this machine (no API, no data leaves the server).

An embedding is a list of 1024 numbers that describes what a text means. Two texts with
similar meaning get similar lists, even in different languages.
"""

from functools import lru_cache

import numpy as np

MODEL_NAME = "BAAI/bge-m3"


@lru_cache
def _model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(MODEL_NAME, device="cpu")


def embed(texts: list[str], batch_size: int = 8) -> np.ndarray:
    """Return one normalized 1024-number vector per text (cosine similarity = dot product)."""
    return _model().encode(texts, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=False)


def embed_query(question: str) -> np.ndarray:
    return embed([question])[0]
