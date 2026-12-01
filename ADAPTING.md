# Adapting Drive RAG Lab to a company

The engine is generic. Everything that belongs to one company lives in one folder, `companies/<id>/`, and is picked with one setting in `.env`: `COMPANY=<id>`. NordFroid Logistique (fictional) is the demo profile; `companies/_template/` is an empty one to copy.

## What is generic, what is company-specific

| Part | Generic (same for every company) | Company-specific (in `companies/<id>/` or `.env`) |
|---|---|---|
| Documents | Drive sync, parsing of Docs, Sheets, Word, Excel, PDF | Which Drive folder (`DRIVE_ROOT_FOLDER_ID` in `.env`) |
| Permissions | Filter inside every search, leak test | Folder to group mapping and demo users (`users.yaml`) |
| Languages | BGE-M3 embeddings and reranker (100+ languages) | Languages used and main language (`company.yaml`); built in: fr, en, nl, de, es, it, pt |
| Prompts | Answer rules, citations, "I don't know", fact check | Company name, one-line description, teams to suggest (`company.yaml`) |
| Search and quality | Hybrid search, rerank, context lines, corrective loop (`config.yaml`) | Nothing to change; tune `config.yaml` only if the company's evaluation says so |
| Models | Provider interface: local (Ollama) or cloud (Claude) | Which models, on which server (`config.yaml`) |
| Evaluation | Metrics, ablation table, leak and refusal tests | The test questions (`golden.jsonl`), written with the company's experts |
| Data | Database schema | Its own database (`DATABASE_URL` in `.env`) |

## Set it up for a new company

1. **Copy the template:** `companies/_template/` to `companies/<id>/` (for example `companies/acme/`).
2. **Fill `company.yaml`:** name, one-line description, main language, languages, teams to suggest.
3. **Fill `users.yaml`:** which Drive subfolder belongs to which group, and 2 or 3 demo users.
4. **Fill `.env`:** `COMPANY=<id>`, the Drive folder ID, and a new database in `DATABASE_URL` (for example `.../drive_rag_acme`).
5. **Create the database, sync and index:**

```bash
bash scripts/start_db.sh drive_rag_acme
```

```bash
uv run python -m src.drive_sync
```

```bash
uv run python scripts/build_index.py
```

6. **Write the test questions** (`golden.jsonl`) with people who know the documents: 40 to 100 real questions, with the same mix as the demo (direct, synonyms, codes, other languages, several passages, permission, no answer). Then measure before anyone uses it:

```bash
uv run python -m src.evaluate "1. First run"
```

```bash
uv run python scripts/permission_test.py
```

7. **Go live only if** the permission test shows 0 leaks and the refusal tests pass.

Without the test questions there is no proof that it works for that company's documents. This step matters more than any model choice.

## Selling it to client companies

**One deployment per client.** Each client gets its own `.env`, its own database, its own document source and its own model server (or its own installation on its own servers). Only the code is shared. One client's documents can never appear in another client's answers, and each client can keep its data on its own infrastructure, which is often a condition for buying.

**What a real deployment adds to this prototype:**

| Topic | Prototype | Production |
|---|---|---|
| Drive access | One person's Google account (OAuth) | Service account with domain-wide delegation, set up by the client's admin |
| Who belongs to which group | `users.yaml` | Read from the client's directory (Google Groups), refreshed regularly |
| Permission changes | Re-read at each sync | Periodic re-sync, plus a live permission check on the final passages at question time |
| Other document stores | Google Drive only | One new connector per source (SharePoint, file shares): only `src/drive_sync.py` is source-specific |
| Speed | CPU, 1 to 2 minutes per answer with the corrective loop | GPU server: a few seconds; larger models for answers and checks |
| Quality proof | 40 fictional questions | The client's own questions, re-measured after every change |
| Operations | Logs in `query_log` | Monitoring, usage reports, feedback button, admin page |

## Questions to ask a company before adapting it

1. Where are the documents (Google Drive, shared drives, SharePoint), roughly how many, and in which formats?
2. Which languages do employees ask in, and which languages are the documents in?
3. How are access rights managed today (Google Groups, per-folder sharing)?
4. Where must the system run (company servers, private cloud) and is a GPU available?
5. What are the 20 questions employees ask most often, and who answers them today?
6. Who owns each document set, so outdated versions get flagged?
7. What would make the pilot a success (time saved, fewer tickets, answer accuracy)?
