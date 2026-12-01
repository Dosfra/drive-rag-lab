"""Google Drive access: sign-in, listing files, downloading, reading permissions, syncing to Postgres.

Read-only by design: the only scope requested is drive.readonly.

Sign-in works in two steps because this code runs on a remote machine with no browser:
  1. `start_login()` prints a Google sign-in link.
  2. After approving, the browser lands on a "localhost" page that fails to load.
     The full address of that page is passed to `finish_login(url)`, which
     exchanges it for a token saved in credentials/token.json.
"""

import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import yaml

from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from src import parse, store

load_dotenv()

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
REDIRECT_URI = "http://localhost:8765/"
CLIENT_FILE = Path(os.getenv("GOOGLE_CLIENT_SECRET_FILE", "credentials/client_secret.json"))
TOKEN_FILE = Path(os.getenv("GOOGLE_TOKEN_FILE", "credentials/token.json"))
STATE_FILE = Path("credentials/oauth_state.json")
FOLDER_MIME = "application/vnd.google-apps.folder"


def start_login() -> str:
    """Create the Google sign-in link and remember the PKCE verifier for step 2."""
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES, redirect_uri=REDIRECT_URI)
    url, state = flow.authorization_url(access_type="offline", prompt="consent")
    STATE_FILE.write_text(json.dumps({"state": state, "code_verifier": flow.code_verifier}))
    return url


def finish_login(redirected_url: str) -> None:
    """Exchange the address Google redirected to for a reusable token."""
    saved = json.loads(STATE_FILE.read_text())
    flow = InstalledAppFlow.from_client_secrets_file(
        str(CLIENT_FILE), SCOPES, redirect_uri=REDIRECT_URI, state=saved["state"]
    )
    flow.code_verifier = saved["code_verifier"]
    os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"  # the redirect is http://localhost, nothing travels over it
    flow.fetch_token(authorization_response=redirected_url)
    TOKEN_FILE.write_text(flow.credentials.to_json())
    STATE_FILE.unlink(missing_ok=True)


def get_service():
    """Return an authenticated Drive v3 client, refreshing the token if needed."""
    if not TOKEN_FILE.exists():
        raise RuntimeError("Not signed in yet: run scripts/drive_login.py first.")
    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if not creds.valid and creds.refresh_token:
        creds.refresh(Request())
        TOKEN_FILE.write_text(creds.to_json())
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def list_folder(service, folder_id: str, path: str = "") -> list[dict]:
    """List every file under a folder, recursively, with its folder path."""
    files, page_token = [], None
    while True:
        resp = service.files().list(
            q=f"'{folder_id}' in parents and trashed = false",
            fields="nextPageToken, files(id, name, mimeType, modifiedTime, webViewLink, "
                   "permissions(type, role, emailAddress, domain))",
            pageSize=200,
            pageToken=page_token,
        ).execute()
        for f in resp.get("files", []):
            if f["mimeType"] == FOLDER_MIME:
                files += list_folder(service, f["id"], f"{path}{f['name']}/")
            else:
                f["folder"] = path.rstrip("/") or "(root)"
                files.append(f)
        page_token = resp.get("nextPageToken")
        if not page_token:
            return files


# ---------------------------------------------------------------- download

EXPORTS = {  # Google-native files have no bytes of their own: they must be exported
    parse.GOOGLE_DOC: "text/markdown",
    parse.GOOGLE_SHEET: parse.XLSX,  # xlsx keeps every tab (CSV export would keep only the first)
}


def download(service, f: dict) -> bytes:
    if f["mimeType"] in EXPORTS:
        try:
            return service.files().export(fileId=f["id"], mimeType=EXPORTS[f["mimeType"]]).execute()
        except Exception:
            if f["mimeType"] != parse.GOOGLE_DOC:
                raise
            return service.files().export(fileId=f["id"], mimeType="text/plain").execute()
    return service.files().get_media(fileId=f["id"]).execute()


# ------------------------------------------------------------- permissions

def drive_principals(permissions: list[dict]) -> list[str]:
    """Real Drive permissions -> principal strings: user:x, group:x, domain:x, anyone."""
    out = []
    for p in permissions:
        if p["type"] in ("user", "group") and p.get("emailAddress"):
            out.append(f"{p['type']}:{p['emailAddress'].lower()}")
        elif p["type"] == "domain":
            out.append(f"domain:{p['domain'].lower()}")
        elif p["type"] == "anyone":
            out.append("anyone")
    return out


def allowed_principals(f: dict, folder_groups: dict) -> list[str]:
    """Who may read this file = its real Drive permissions + the simulated group of its top folder."""
    top_folder = f["folder"].split("/")[0]
    principals = drive_principals(f.get("permissions", []))
    if top_folder in folder_groups:
        principals.append(folder_groups[top_folder])
    return sorted(set(principals))


# -------------------------------------------------------------------- sync

def drive_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def title_of(name: str) -> str:
    """'PRO-014_x.docx' -> 'PRO-014_x'. Google Docs have no extension, so they stay as they are."""
    stem, dot, ext = name.rpartition(".")
    return stem if dot and ext.lower() in {"docx", "xlsx", "pdf"} else name


def sync(conn, service, root_id: str, folder_groups: dict, log=print) -> dict:
    """Bring Postgres in line with Drive. Only new or changed files are downloaded and parsed."""
    files = list_folder(service, root_id)
    known = store.existing_documents(conn)
    stats = {"new": 0, "changed": 0, "unchanged": 0, "permissions_updated": 0, "removed": 0, "failed": 0}

    for f in files:
        if "permissions" not in f:  # not always returned by files.list (e.g. shared drives)
            f["permissions"] = service.permissions().list(
                fileId=f["id"], fields="permissions(type, role, emailAddress, domain)").execute()["permissions"]
        principals = allowed_principals(f, folder_groups)
        old = known.get(f["id"])

        # 1. Same modification time: content cannot have changed. Permissions still can.
        if old and old["modified_time"] == drive_time(f["modifiedTime"]):
            stats["unchanged"] += 1
            if sorted(old["allowed_principals"]) != principals:
                store.update_permissions(conn, f["id"], principals, f["permissions"])
                stats["permissions_updated"] += 1
            continue

        # 2. New or modified: download, then compare the content hash.
        try:
            data = download(service, f)
        except Exception as e:  # one bad file must not stop the whole sync
            log(f"  ! could not download {f['name']}: {e}")
            stats["failed"] += 1
            continue
        content_hash = hashlib.sha256(data).hexdigest()
        if old and old["content_hash"] == content_hash:
            store.touch_document(conn, f["id"], f["modifiedTime"])
            if sorted(old["allowed_principals"]) != principals:
                store.update_permissions(conn, f["id"], principals, f["permissions"])
                stats["permissions_updated"] += 1
            stats["unchanged"] += 1
            continue

        text = parse.parse(data, f["mimeType"])
        store.upsert_document(conn, {
            "drive_file_id": f["id"], "title": title_of(f["name"]),
            "mime_type": f["mimeType"], "folder": f["folder"], "modified_time": f["modifiedTime"],
            "content_hash": content_hash, "web_link": f.get("webViewLink"), "language": parse.detect_language(text),
            "allowed_principals": principals, "drive_permissions": f["permissions"], "text": text,
        })
        stats["changed" if old else "new"] += 1
        log(f"  {'updated' if old else 'added  '} {f['folder']}/{f['name']}")

    # 3. Files that left the Drive folder (deleted, trashed or moved out): remove them and their chunks.
    for file_id in set(known) - {f["id"] for f in files}:
        store.delete_document(conn, file_id)
        stats["removed"] += 1
    return stats


def load_folder_groups() -> dict:
    from src.company import USERS_FILE
    return yaml.safe_load(USERS_FILE.read_text(encoding="utf-8"))["folder_groups"]


if __name__ == "__main__":
    import time

    conn = store.connect()
    store.init_schema(conn)
    t0 = time.time()
    stats = sync(conn, get_service(), os.environ["DRIVE_ROOT_FOLDER_ID"], load_folder_groups())
    print(f"Sync done in {time.time() - t0:.1f}s: {stats}")
    sys.exit(1 if stats["failed"] else 0)
