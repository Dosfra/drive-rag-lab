"""Stage 0 check: can we reach the database and the Drive test folder?"""

import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.drive_sync import get_service, list_folder  # noqa: E402

load_dotenv()

with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
    exts = conn.execute("select extname, extversion from pg_extension order by 1").fetchall()
    print("Database OK. Extensions:", ", ".join(f"{n} {v}" for n, v in exts))

folder_id = os.getenv("DRIVE_ROOT_FOLDER_ID")
if not folder_id:
    sys.exit("DRIVE_ROOT_FOLDER_ID is not set in .env yet.")
service = get_service()
root = service.files().get(fileId=folder_id, fields="name").execute()
files = list_folder(service, folder_id)
print(f"Drive OK. Folder '{root['name']}' contains {len(files)} file(s).")
for f in files:
    print(f"  {f['folder']:<12} {f['name']}  ({f['mimeType']})")
