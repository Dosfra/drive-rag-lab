"""Find the chunks that best match a question, among the chunks the user is allowed to read.

Two searches, then fusion, then (optionally) reranking:
  - vector search: closeness in meaning (BGE-M3 embeddings, cosine similarity)
  - keyword search: exact words and codes (Postgres full-text search, 'simple' config, accents removed)
  - reciprocal rank fusion (RRF): each chunk gets 1/(k + rank) from each list it appears in;
    the sums give one merged ranking without having to compare scores of different kinds.
  - reranking: a cross-encoder re-reads the top 20 fused candidates with the question and keeps the best.

The permission filter is part of every SQL query (`allowed_principals && user_principals`),
so restricted text never leaves the database: it cannot reach the reranker or the LLM.
"""

import math
from functools import lru_cache
from pathlib import Path

import yaml

from src.company import USERS_FILE, profile
from src.embed import embed_query

ROOT = Path(__file__).resolve().parent.parent


@lru_cache
def users() -> dict:
    return yaml.safe_load(USERS_FILE.read_text(encoding="utf-8"))["users"]


def principals_for(user_id: str) -> list[str]:
    """Everything that can grant this user access: their groups, plus files shared with 'anyone'."""
    return users()[user_id]["groups"] + ["anyone"]


def vector_search(conn, question: str, user_id: str, k: int = 10) -> list[dict]:
    """Top-k chunks by cosine similarity between the question and the chunk embeddings."""
    q = embed_query(question)
    conn.execute("set hnsw.ef_search = 200")  # look at enough neighbours that the filter never starves the result
    rows = conn.execute(
        """
        select c.id, c.drive_file_id, d.title, d.folder, d.modified_time, d.web_link, c.chunk_index, c.text,
               1 - (c.embedding <=> %(q)s) as score
        from chunks c join documents d using (drive_file_id)
        where c.allowed_principals && %(p)s::text[]
        order by c.embedding <=> %(q)s
        limit %(k)s
        """,
        {"q": q, "p": principals_for(user_id), "k": k},
    ).fetchall()
    cols = ["id", "drive_file_id", "title", "folder", "modified_time", "web_link", "chunk_index", "text", "vector_score"]
    return [dict(zip(cols, r)) for r in rows]


# Small words that carry no meaning for search, per language. Without them, an OR query
# on "que faire en cas de..." would match almost every chunk. Only the company's languages are used.
STOPWORDS_BY_LANGUAGE = {
    "fr": """a au aux avec ce ces cette d dans de des du elle en est et etre il ils je l la le les leur lui ma mais me
             mes mon n ne nos notre nous on ou par pas pour qu que qui sa se ses son sont sur ta te tes ton tu un une
             vos votre vous y quel quelle quels quelles combien comment quand ou faut faire peut puis-je dois est-ce""",
    "en": """the of and to in is are for on at by be with from that this it as an or what how when which who do does
             can must should""",
    "nl": "de het een en van is op met voor zijn bij wordt worden wat hoe wanneer welke",
    "de": """der die das den dem des ein eine einen und oder ist sind wird werden mit für auf in im zu bei von
             was wie wann wer welche welcher muss müssen kann ich wir""",
    "es": """el la los las un una unos de del y o es son en para por con que qué cuál cuándo cómo quién se debe
             puedo hay al""",
    "it": """il lo la i gli le un una di del della dei e o è sono in per con che come quando quale chi si deve
             posso al""",
    "pt": """o a os as um uma de do da dos das e ou é são em para por com que qual quando como quem se deve
             posso ao""",
}
STOPWORDS = set(" ".join(STOPWORDS_BY_LANGUAGE[l] for l in profile()["languages"]).split())


def keyword_terms(conn, question: str) -> list[str]:
    """Question -> its meaningful words, tokenized exactly like the chunks (lower case, no accents)."""
    lexemes = conn.execute("select unnest(tsvector_to_array(to_tsvector('simple', f_unaccent(%s))))",
                           (question,)).fetchall()
    return [l[0] for l in lexemes if l[0] not in STOPWORDS and len(l[0].strip("-")) > 1]


def keyword_search(conn, question: str, user_id: str, k: int = 40) -> list[dict]:
    """Top-k chunks by keyword match, BM25-style: a rare word (like the code '-204') counts much more
    than a common one (like 'alerte'). Score = sum over matched words of their IDF (inverse document
    frequency), computed over the chunks this user may read."""
    terms = keyword_terms(conn, question)
    if not terms:
        return []
    p = principals_for(user_id)
    counts = conn.execute(
        "select count(*), " + ", ".join(f"count(*) filter (where tsv @@ to_tsquery('simple', %(t{i})s))"
                                         for i in range(len(terms)))
        + " from chunks where allowed_principals && %(p)s::text[]",
        {"p": p, **{f"t{i}": _quoted(t) for i, t in enumerate(terms)}},
    ).fetchone()
    n, dfs = counts[0], counts[1:]
    idf = {t: math.log(1 + (n - df + 0.5) / (df + 0.5)) for t, df in zip(terms, dfs) if df}
    if not idf:
        return []
    score_sql = " + ".join(f"(case when c.tsv @@ to_tsquery('simple', %(t{i})s) then {w:.6f} else 0 end)"
                           for i, w in enumerate(idf.values()))
    params = {"p": p, "k": k, "any": " | ".join(_quoted(t) for t in idf),
              **{f"t{i}": _quoted(t) for i, t in enumerate(idf)}}
    rows = conn.execute(
        f"""
        select c.id, c.drive_file_id, d.title, d.folder, d.modified_time, d.web_link, c.chunk_index, c.text,
               {score_sql} as score
        from chunks c join documents d using (drive_file_id)
        where c.allowed_principals && %(p)s::text[] and c.tsv @@ to_tsquery('simple', %(any)s)
        order by score desc
        limit %(k)s
        """,
        params,
    ).fetchall()
    cols = ["id", "drive_file_id", "title", "folder", "modified_time", "web_link", "chunk_index", "text", "keyword_score"]
    return [dict(zip(cols, r)) for r in rows]


def _quoted(term: str) -> str:
    return "'" + term.replace("'", "''") + "'"


def rrf_fuse(lists: dict[str, list[dict]], rrf_k: int = 60) -> list[dict]:
    """Reciprocal rank fusion. Keeps each chunk's rank and score from every list (shown in the UI)."""
    merged: dict[int, dict] = {}
    for name, results in lists.items():
        for rank, chunk in enumerate(results, start=1):
            entry = merged.setdefault(chunk["id"], {**chunk, "rrf_score": 0.0})
            entry[f"{name}_rank"] = rank
            entry[f"{name}_score"] = chunk.get(f"{name}_score")
            entry["rrf_score"] += 1 / (rrf_k + rank)
    return sorted(merged.values(), key=lambda c: c["rrf_score"], reverse=True)


def removed_by_permissions(conn, question: str, user_id: str, top_n: int = 20) -> dict:
    """How many restricted passages (and files) would have reached the top-n of vector search if
    there were no permission filter. Only ids and principals are read, never the text: this is a
    count for the "How I found this" panel, and nothing restricted leaves the database."""
    q = embed_query(question)
    rows = conn.execute(
        """select drive_file_id from (
             select drive_file_id, allowed_principals from chunks order by embedding <=> %(q)s limit %(n)s
           ) t where not (allowed_principals && %(p)s::text[])""",
        {"q": q, "n": top_n, "p": principals_for(user_id)},
    ).fetchall()
    return {"passages": len(rows), "files": len({r[0] for r in rows})}


def retrieve_with_trace(conn, question: str, user_id: str, config: dict, k: int | None = None) -> dict:
    """Run the configured search steps and keep every intermediate list (used by the permission
    test and by the "How I found this" panel)."""
    k = k or config["retrieval"]["top_k"]
    toggles, r = config["toggles"], config["retrieval"]
    trace = {"vector": [], "keyword": [], "fused": [], "reranked": [], "final": []}
    if not toggles.get("hybrid"):
        trace["vector"] = vector_search(conn, question, user_id, max(k, 40))
        trace["final"] = trace["vector"][:k]
        return trace
    trace["vector"] = vector_search(conn, question, user_id, 40)
    trace["keyword"] = keyword_search(conn, question, user_id, 40)
    trace["fused"] = rrf_fuse({"vector": trace["vector"], "keyword": trace["keyword"]}, r["rrf_k"])
    if not toggles.get("rerank"):
        trace["final"] = trace["fused"][:k]
        return trace
    from src.rerank import rerank  # loaded only when used: the model takes a few seconds to load
    trace["reranked"] = rerank(question, [dict(c) for c in trace["fused"][: r["candidate_k"]]], k)
    trace["final"] = trace["reranked"]
    return trace


def retrieve(conn, question: str, user_id: str, config: dict, k: int | None = None) -> list[dict]:
    """Entry point used by answering and evaluation. Steps are switched on in config.yaml (toggles)."""
    return retrieve_with_trace(conn, question, user_id, config, k)["final"]
