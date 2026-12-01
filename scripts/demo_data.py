"""A ready-made copy of the indexed demo documents, so the demo can run without Google Drive.

  uv run python scripts/demo_data.py export   -> data/nordfroid_demo.jsonl.gz (from this database)
  uv run python scripts/demo_data.py load     -> fills an empty database from that file

Used by the GitHub Codespace (.devcontainer/), where nobody signs in to Drive. The copy holds the
fictional NordFroid documents, their passages, context lines, embeddings and permissions. Personal
data is removed on export: the Drive owner's email address becomes "owner".
"""

import gzip
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import ROOT, store  # noqa: E402

FILE = ROOT / "data" / "nordfroid_demo.jsonl.gz"
DOC_COLS = ["drive_file_id", "title", "mime_type", "folder", "modified_time", "content_hash", "web_link",
            "language", "allowed_principals", "drive_permissions", "text"]
CHUNK_COLS = ["id", "drive_file_id", "chunk_index", "text", "context", "embedding", "tsv", "allowed_principals"]
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def anonymize_principals(principals: list[str]) -> list[str]:
    return ["user:owner" if p.startswith("user:") and EMAIL.search(p) else p for p in principals]


def anonymize_permissions(perms):
    if not perms:
        return perms
    return [{k: ("owner" if k in ("emailAddress", "displayName") else v) for k, v in p.items()} for p in perms]


def export(conn) -> None:
    FILE.parent.mkdir(exist_ok=True)
    n_docs = n_chunks = 0
    with gzip.open(FILE, "wt", encoding="utf-8") as f:
        for row in conn.execute(f"select {', '.join(DOC_COLS)} from documents order by drive_file_id"):
            d = dict(zip(DOC_COLS, row))
            d["modified_time"] = d["modified_time"].isoformat()
            d["allowed_principals"] = anonymize_principals(d["allowed_principals"])
            d["drive_permissions"] = anonymize_permissions(d["drive_permissions"])
            f.write(json.dumps({"table": "documents", "row": d}, ensure_ascii=False) + "\n")
            n_docs += 1
        cols = ", ".join(c if c != "tsv" else "tsv::text" for c in CHUNK_COLS)
        for row in conn.execute(f"select {cols} from chunks order by id"):
            c = dict(zip(CHUNK_COLS, row))
            c["embedding"] = [round(float(x), 6) for x in c["embedding"].to_list()]
            c["allowed_principals"] = anonymize_principals(c["allowed_principals"])
            f.write(json.dumps({"table": "chunks", "row": c}, ensure_ascii=False) + "\n")
            n_chunks += 1
    text = gzip.open(FILE, "rt", encoding="utf-8").read()
    left = {e.rstrip(".") for e in EMAIL.findall(text) if not e.rstrip(".").endswith(".example")}  # fictional addresses end in .example
    print(f"Exported {n_docs} documents and {n_chunks} passages to {FILE.relative_to(ROOT)} "
          f"({FILE.stat().st_size // 1024} KB). Real-looking email addresses left: {sorted(left) or 'none'}")


def load(conn) -> None:
    store.init_schema(conn)
    if conn.execute("select count(*) from documents").fetchone()[0]:
        print("The database already has documents: nothing loaded.")
        return
    docs, chunks = [], []
    with gzip.open(FILE, "rt", encoding="utf-8") as f:
        for line in f:
            item = json.loads(line)
            (docs if item["table"] == "documents" else chunks).append(item["row"])
    with conn.cursor() as cur:
        cur.executemany(f"insert into documents ({', '.join(DOC_COLS)}) values ({', '.join(['%s'] * len(DOC_COLS))})",
                        [[json.dumps(d[c]) if c == "drive_permissions" else d[c] for c in DOC_COLS] for d in docs])
        cur.executemany(f"""insert into chunks ({', '.join(CHUNK_COLS)})
                            values (%s, %s, %s, %s, %s, %s::vector, %s::tsvector, %s)""",
                        [[str(c[k]) if k == "embedding" else c[k] for k in CHUNK_COLS] for c in chunks])
    conn.execute("select setval('chunks_id_seq', (select max(id) from chunks))")
    print(f"Loaded {len(docs)} documents and {len(chunks)} passages.")


if __name__ == "__main__":
    {"export": export, "load": load}[sys.argv[1]](store.connect())
