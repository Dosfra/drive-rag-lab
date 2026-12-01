"""Postgres storage: schema, document upserts and deletes.

One database holds everything: document metadata, chunk text, embeddings (pgvector),
keyword index (tsvector) and permissions (allowed_principals). Keeping permissions next
to the vectors means a single SQL query can say "similar AND allowed for this user".
"""

import os

import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from psycopg.types.json import Jsonb

load_dotenv()

SCHEMA = """
create extension if not exists vector;
create extension if not exists unaccent;

-- unaccent() is not marked immutable, so wrap it to use it inside indexes.
create or replace function f_unaccent(text) returns text
  language sql immutable parallel safe
  as $$ select public.unaccent('public.unaccent'::regdictionary, $1) $$;

create table if not exists documents (
  drive_file_id      text primary key,
  title              text not null,
  mime_type          text not null,
  folder             text not null,
  modified_time      timestamptz not null,
  content_hash       text not null,
  web_link           text,
  language           text,
  allowed_principals text[] not null,
  drive_permissions  jsonb,          -- raw permissions as read from Drive
  text               text,           -- parsed, cleaned Markdown
  synced_at          timestamptz not null default now()
);

create table if not exists chunks (
  id                 bigserial primary key,
  drive_file_id      text not null references documents(drive_file_id) on delete cascade,
  chunk_index        int not null,
  text               text not null,
  context            text,           -- Stage 6: one-line contextual summary
  embedding          vector(1024),
  tsv                tsvector,
  allowed_principals text[] not null
);
create index if not exists chunks_principals_idx on chunks using gin (allowed_principals);
create index if not exists chunks_tsv_idx on chunks using gin (tsv);
create index if not exists chunks_embedding_idx on chunks using hnsw (embedding vector_cosine_ops);

create table if not exists query_log (
  id            bigserial primary key,
  ts            timestamptz not null default now(),
  user_id       text not null,
  question      text not null,
  rewritten     text,
  retrieved_ids bigint[],
  reranked_ids  bigint[],
  answer        text,
  latency_ms    int
);
"""


def connect() -> psycopg.Connection:
    conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
    conn.execute("create extension if not exists vector")
    register_vector(conn)
    return conn


def init_schema(conn) -> None:
    conn.execute(SCHEMA)


def existing_documents(conn) -> dict[str, dict]:
    rows = conn.execute("select drive_file_id, modified_time, content_hash, allowed_principals from documents").fetchall()
    return {r[0]: {"modified_time": r[1], "content_hash": r[2], "allowed_principals": r[3]} for r in rows}


def upsert_document(conn, doc: dict) -> None:
    """Insert or replace a document. Its old chunks are deleted: they no longer match the text."""
    conn.execute("delete from chunks where drive_file_id = %s", (doc["drive_file_id"],))
    conn.execute(
        """
        insert into documents (drive_file_id, title, mime_type, folder, modified_time, content_hash,
                               web_link, language, allowed_principals, drive_permissions, text, synced_at)
        values (%(drive_file_id)s, %(title)s, %(mime_type)s, %(folder)s, %(modified_time)s, %(content_hash)s,
                %(web_link)s, %(language)s, %(allowed_principals)s, %(drive_permissions)s, %(text)s, now())
        on conflict (drive_file_id) do update set
          title = excluded.title, mime_type = excluded.mime_type, folder = excluded.folder,
          modified_time = excluded.modified_time, content_hash = excluded.content_hash,
          web_link = excluded.web_link, language = excluded.language,
          allowed_principals = excluded.allowed_principals, drive_permissions = excluded.drive_permissions,
          text = excluded.text, synced_at = now()
        """,
        {**doc, "drive_permissions": Jsonb(doc["drive_permissions"])},
    )


def touch_document(conn, file_id: str, modified_time: str) -> None:
    """Content is identical; only record the new modification time."""
    conn.execute("update documents set modified_time = %s, synced_at = now() where drive_file_id = %s",
                 (modified_time, file_id))


def update_permissions(conn, file_id: str, principals: list[str], raw: list[dict]) -> None:
    """Permissions can change without the content changing: update the document and all its chunks."""
    conn.execute("update documents set allowed_principals = %s, drive_permissions = %s where drive_file_id = %s",
                 (principals, Jsonb(raw), file_id))
    conn.execute("update chunks set allowed_principals = %s where drive_file_id = %s", (principals, file_id))


def delete_document(conn, file_id: str) -> None:
    """Remove a document that left Drive. Its chunks go with it (on delete cascade)."""
    conn.execute("delete from documents where drive_file_id = %s", (file_id,))


# ------------------------------------------------------------------ chunks

def documents_without_chunks(conn) -> list[dict]:
    rows = conn.execute("""select drive_file_id, title, text, allowed_principals from documents d
                           where not exists (select 1 from chunks c where c.drive_file_id = d.drive_file_id)""").fetchall()
    return [dict(zip(["drive_file_id", "title", "text", "allowed_principals"], r)) for r in rows]


def insert_chunks(conn, doc: dict, chunks: list[dict]) -> None:
    """chunks: [{text, context, index_text, embedding}]. The keyword index (tsv) reads the same
    text as the embedding: title + optional context + chunk, lower-cased and without accents."""
    with conn.cursor() as cur:
        cur.executemany(
            """insert into chunks (drive_file_id, chunk_index, text, context, embedding, tsv, allowed_principals)
               values (%s, %s, %s, %s, %s, to_tsvector('simple', f_unaccent(%s)), %s)""",
            [(doc["drive_file_id"], i, c["text"], c.get("context"), c["embedding"], c["index_text"],
              doc["allowed_principals"]) for i, c in enumerate(chunks)],
        )


def delete_all_chunks(conn) -> None:
    conn.execute("delete from chunks")
