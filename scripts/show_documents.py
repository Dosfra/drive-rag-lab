"""Print the documents table (title, folder, type, language, who can read it), or one parsed document.

  uv run python scripts/show_documents.py              -> the table
  uv run python scripts/show_documents.py <title part>  -> the parsed text of one document
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import store  # noqa: E402

TYPES = {"application/vnd.google-apps.document": "GDoc", "application/vnd.google-apps.spreadsheet": "GSheet",
         "application/pdf": "PDF", "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "DOCX",
         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "XLSX"}

conn = store.connect()
if len(sys.argv) > 1:
    row = conn.execute("select title, folder, language, text from documents where title ilike %s limit 1",
                       (f"%{sys.argv[1]}%",)).fetchone()
    print(f"# {row[0]}  ({row[1]}, {row[2]})\n\n{row[3]}")
    sys.exit()

rows = conn.execute("""select title, folder, mime_type, language, allowed_principals, length(text)
                       from documents order by folder, title""").fetchall()
print(f"| Title | Folder | Type | Lang | Simulated groups | Real Drive permissions | Chars |\n|---|---|---|---|---|---|---|")
for title, folder, mime, lang, principals, n in rows:
    groups = ", ".join(p for p in principals if p.startswith("group:"))
    real = [p for p in principals if not p.startswith("group:")]
    real_txt = f"{len(real)} ({', '.join(p.split(':')[0] for p in real)})"
    print(f"| {title} | {folder} | {TYPES.get(mime, mime)} | {lang} | {groups} | {real_txt} | {n} |")
