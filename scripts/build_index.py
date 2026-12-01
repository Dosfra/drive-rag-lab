"""Chunk and embed every document that has no chunks yet (new or changed since the last run).

  uv run python scripts/build_index.py          -> index what is missing
  uv run python scripts/build_index.py --all    -> drop all chunks and rebuild (after changing chunk settings)
"""

import sys
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import store  # noqa: E402
from src.chunk import contextualize, count_tokens, embedding_text, split_document  # noqa: E402
from src.embed import embed  # noqa: E402

config = yaml.safe_load(Path("config.yaml").read_text())
cfg, use_context = config["chunking"], config["toggles"].get("contextual", False)
conn = store.connect()
if "--all" in sys.argv:
    store.delete_all_chunks(conn)

t0, n_chunks, sizes = time.time(), 0, []
docs = store.documents_without_chunks(conn)
for doc in docs:
    texts = split_document(doc["text"], cfg["chunk_size_tokens"], cfg["chunk_overlap_tokens"])
    contexts = contextualize(doc["title"], doc["text"], texts, config) if use_context else [None] * len(texts)
    index_texts = [embedding_text(doc["title"], t, ctx) for t, ctx in zip(texts, contexts)]
    vectors = embed(index_texts)
    store.insert_chunks(conn, doc, [{"text": t, "context": ctx, "index_text": it, "embedding": v}
                                    for t, ctx, it, v in zip(texts, contexts, index_texts, vectors)])
    if use_context:
        print(f"  {doc['title']}: {len(texts)} chunks contextualized ({time.time() - t0:.0f}s so far)", flush=True)
    n_chunks += len(texts)
    sizes += [count_tokens(t) for t in texts]
if sizes:
    print(f"Indexed {len(docs)} documents into {n_chunks} chunks in {time.time() - t0:.0f}s "
          f"({'with' if use_context else 'without'} contextual lines) "
          f"(tokens per chunk: min {min(sizes)}, avg {sum(sizes) // len(sizes)}, max {max(sizes)})")
else:
    print("Nothing to index: every document already has chunks.")
