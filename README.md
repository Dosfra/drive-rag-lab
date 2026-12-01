# Drive RAG Lab

A permission-aware, multilingual question-answering assistant over a Google Drive folder. It answers employees' questions from the documents they are allowed to open, cites its sources (title, folder, date, Drive link), and says "I don't know" when the documents do not contain the answer.

It runs entirely on your own machine with open models (no paid API, no document leaves the computer), or, for a fast demo, with free hosted open models on Groq. The project was inspired by an internal document-assistant use case. All data is fictional: the documents belong to "NordFroid Logistique", an invented cold-chain logistics company, and every person, figure and code in them is made up.

## Try it

- **Watch:** [a 2-minute demo video](docs/demo.mp4), in real time with no cuts: a team leader asks three questions (one answered from a Dutch document), is refused a salary question she may not see, and an HR colleague gets the answer.
- **Use it in the browser, nothing to install:** open this repository in a GitHub Codespace (see "Live demo in a GitHub Codespace" below). It loads a ready-made copy of the indexed fictional documents, so no Google sign-in is needed, and answers in about 6 to 12 seconds.

## The problem

- Employees search shared drives by hand, and the answer is often buried in a procedure, a contract or a spreadsheet.
- Documents come in several languages (here French, English and Dutch).
- Not everyone may see everything: salary grids and management notes are restricted.

A search assistant is only useful if it is right, says where the answer comes from, and never shows a restricted file to the wrong person.

## How it works

```mermaid
flowchart LR
    subgraph Indexing["Indexing (once, then only changed files)"]
        D[Google Drive folder<br/>All, Operations, HR, Management] -->|read-only API| S[drive_sync.py<br/>files + permissions]
        S --> P[parse.py<br/>text, headings, tables]
        P --> C[chunk.py<br/>passages + one context line each]
        C --> E[embed.py<br/>BGE-M3 vectors]
        E --> DB[(Postgres<br/>pgvector + full-text<br/>+ allowed groups)]
    end
    subgraph Answering["Answering (graph.py, corrective loop)"]
        Q[Question + user] --> R[Rewrite follow-up<br/>as a full question]
        R --> V[Vector search]
        R --> K[Keyword search]
        V --> F[Fusion RRF]
        K --> F
        F --> RR[Reranker<br/>top 5]
        RR --> G{Relevant?}
        G -->|no, once| RW[Reword and search again] --> V
        G -->|yes| W[Write answer<br/>with citations]
        W --> CK{Every sentence<br/>supported?}
        CK -->|no, once| W2[Rewrite with<br/>larger model] --> CK
        CK -->|still no| IDK["I don't know"]
        CK -->|yes| A[Answer + sources]
    end
    DB -. only passages the user may read .-> V
    DB -. only passages the user may read .-> K
```

| Step | Choice | Why |
|---|---|---|
| Drive access | Google Drive API v3, read-only scope | The app never changes Drive |
| Parsing | Google Docs as Markdown, Sheets as CSV, PDFs with PyMuPDF | Free, local, keeps headings and tables |
| Chunking | About 250 tokens per passage, split on headings, plus one context line per passage written by the local model | Keeps sections whole; the context line tells search what the passage is about, in the company's main language |
| Embeddings | BGE-M3, local | Open model, 100+ languages: a French question finds a Dutch document |
| Search | Postgres with pgvector (meaning) and full-text search (exact words and codes such as ALR-204), merged with reciprocal rank fusion | One database for vectors, keywords and permissions |
| Reranker | bge-reranker-v2-m3, local | Reads question and passage together, across languages |
| Answer model | Local: Qwen2.5 3B through Ollama writes, Qwen2.5 7B checks and rewrites. Fast demo: Qwen3.8 27B and gpt-oss-120b on Groq's free tier | Self-hostable by default; one setting (`LLM_PROVIDER`) swaps the models. Any model can be plugged into `src/llm.py` (Claude is supported but untested, as it needs paid credit) |
| Corrective loop | LangGraph: reword and retry search once, check every sentence, rewrite once, else "I don't know" | Fixes the small model's mistakes before the user sees them |
| Interface | Streamlit chat with a user picker and a "How I found this" panel | Shows the sources, scores and the steps behind each answer |

Each file in `src/` does one job: `drive_sync.py` (Drive), `parse.py`, `chunk.py`, `embed.py`, `store.py` (database), `retrieve.py` (search and permission filter), `rerank.py`, `answer.py` (prompt, citations), `graph.py` (corrective loop), `llm.py` (model providers), `evaluate.py` (metrics), `company.py` (company profile). `app.py` is the interface.

## How permissions work

A user must never get an answer drawn from a file they cannot open.

1. **At sync time**, `drive_sync.py` reads each file's real Drive permissions (users, groups, domain, "anyone with the link") and stores them. Because this demo uses a single Google account, people are simulated: each Drive subfolder maps to a group (`All`, `Operations`, `HR`, `Management`), and `companies/nordfroid/users.yaml` defines three fictional users (Léa in operations, Marc in HR, Sofia in management). A file's allowed list is its Drive permissions plus its folder's group, copied onto every passage.
2. **At question time**, every search query includes the filter `allowed_principals && user_principals` inside the SQL itself. A restricted passage is never returned by the database, so it never reaches the reranker, the answer model or the screen.
3. **In the interface**, the "How I found this" panel shows how many passages the filter removed, as a count only, never their content. Switching user starts a new conversation, so one user's answers are not reused for another.
4. **Tested:** `scripts/permission_test.py` asks all 40 test questions as all 3 users and checks every passage returned by every search step (11,842 passages): **0 leaks**. Users who must not see an answer are refused 8/8; users who may see it get it 4/4.

**What production would add:** a service account with domain-wide delegation instead of one person's login; group membership read from Google Groups instead of `users.yaml`; a periodic permission re-sync; and a live permission check on the final passages at question time, so a file un-shared five minutes ago is already excluded.

## Results

Measured on 40 test questions written with the corpus (`companies/nordfroid/golden.jsonl`): 10 direct, 6 synonym, 6 exact code, 5 cross-lingual, 5 multi-passage, 4 permission and 4 unanswerable. Search metrics use the 32 questions that have a source. Rows 1 to 5 ran on a 4-core CPU without a GPU; row 6 swaps only the answer models for larger hosted ones. Full details, per question type and per stage, are in [EVAL_RESULTS.md](EVAL_RESULTS.md).

| Version | Hit rate at 5 | MRR | Recall at 10 | Faithfulness | Answer relevancy | Leaks | Avg latency |
|---|---|---|---|---|---|---|---|
| 1. Vector only | 0.97 | 0.94 | 0.97 | 0.84 | 0.80 | 0 | 21 s |
| 2. + Hybrid (RRF) | 0.91 | 0.86 | 0.98 | not measured | not measured | 0 | 0.2 s search |
| 3. + Rerank | 1.00 | 0.94 | 1.00 | not measured | not measured | 0 | 9.8 s search |
| 4. + Contextual retrieval | 1.00 | 0.95 | 1.00 | 0.69 | 0.85 | 0 | 26 s |
| 5. + Corrective loop | 0.97 | 0.93 | 0.97 | 0.80 | 0.78 | 0 | 94 s |
| 6. Same loop, hosted open models (Groq) | 1.00 | 0.95 | 1.00 | 0.88 | 0.81 | 0 | 17 s |

- **Hit rate at 5:** share of questions with a correct document in the top 5. **MRR:** how high the first correct document ranks (1.0 = always first). **Recall at 10:** share of all needed documents found in the top 10.
- **Faithfulness** and **answer relevancy** are RAGAS 0.4.4 scores graded by a local 7B model: indicative only, as that judge is noisy.
- **Correct answers, checked by hand against the answer key:** 25/32 (version 1), 25/32 (version 4), 29/32 (version 5, in two separate runs), **32/32 (version 6)**. Unanswerable questions refused 4/4 in every version.

What each step did, in one line each:
1. Vector search alone is already strong on 75 passages.
2. Keyword search helped synonyms and codes but hurt cross-lingual questions.
3. The reranker repaired that: every question has a correct document in its top 5.
4. Context lines gave a small gain on top of the reranker and a clear one without it.
5. The corrective loop did not change search; it fixed wrong answers (25 to 29 correct out of 32).
6. The same loop with larger open models (Qwen3.8 27B writes, gpt-oss-120b checks, free on Groq) answered all 32 correctly, about 6 times faster than the local CPU. These models have open weights, so a company can host them on its own GPU server.

## Run it yourself

Tested on Linux. On macOS it should work as is; on Windows, run the commands in WSL (Windows Subsystem for Linux).

**You need:** Python 3.11 or newer, [uv](https://docs.astral.sh/uv/), [Docker Desktop](https://www.docker.com/products/docker-desktop/) (for the database), [Ollama](https://ollama.com) (for the local models), about 12 GB of free disk space (models), and 8 GB of RAM or more.

**1. Get the code and install the Python packages**

```bash
git clone https://github.com/<your-account>/drive-rag-lab.git
```

```bash
cd drive-rag-lab
```

```bash
uv sync
```

Then download the two search models once (about 4.5 GB):

```bash
uv run python scripts/download_models.py
```

**2. Settings:** copy `.env.example` to `.env`. Fill in `DRIVE_ROOT_FOLDER_ID` (the part after `/folders/` in your Drive folder's address).

```bash
cp .env.example .env
```

**3. Start the database** (Postgres with pgvector, in Docker):

```bash
docker compose up -d
```

**4. Start the local models** (downloads Qwen2.5 3B and 7B from Hugging Face once, about 7 GB; Ollama must be installed):

```bash
bash scripts/setup_ollama.sh
```

**5. Connect Google Drive** (once). In Google Cloud: create a project, enable the Google Drive API, create an OAuth client of type "Desktop app", download its JSON file, and save it as `credentials/client_secret.json`. Then sign in: the first command prints a link; open it, approve read-only access, and paste the address you land on into the second command.

```bash
uv run python scripts/drive_login.py
```

```bash
uv run python scripts/drive_login.py "<the address you landed on>"
```

**6. Put the fictional documents in Drive** (once): upload the four folders of `corpus/` (`All`, `Operations`, `HR`, `Management`) into your Drive folder.

**7. Sync and index** (the first index takes 15 to 30 minutes on a laptop CPU, mostly writing the context lines; later runs only process changed files):

```bash
uv run python -m src.drive_sync
```

```bash
uv run python scripts/build_index.py
```

**8. Open the app** (it opens in your browser at http://localhost:8501):

```bash
uv run streamlit run app.py
```

**Optional, re-run the measurements:**

```bash
uv run python -m src.evaluate "check"
```

```bash
uv run python scripts/permission_test.py
```

## Live demo in a GitHub Codespace

A Codespace is a free cloud computer from GitHub that opens in the browser (personal accounts get 120 core-hours and 15 GB of storage per month for free). This repository's `.devcontainer/` sets it up by itself: Python packages, database, the ready-made demo data (`data/nordfroid_demo.jsonl.gz`, with the Drive owner's email removed), and the two search models. Answers are written and checked by free hosted models on Groq.

1. Create a free Groq account at [console.groq.com](https://console.groq.com) and create an API key (no payment card needed; never add one, so nothing can be charged).
2. In GitHub: **Settings, Codespaces, Secrets, New secret**: name `GROQ_API_KEY`, paste the key, and allow this repository.
3. On this repository's page: **Code, Codespaces, Create codespace on main**. The first start takes 10 to 15 minutes (installing and downloading).
4. When setup is done, start the app in the terminal with `bash .devcontainer/start.sh` (if it is not already running), then open the **Ports** tab and click the globe icon next to port 8501. If the page says it is not working, right-click port 8501, **Stop Forwarding Port**, then **Forward a Port** with `8501`, and open it again. The first page load takes about 20 seconds (loading the search models), then each answer takes about 6 to 12 seconds.
5. To let someone else try it from their own computer: in the **Ports** tab, right-click port 8501, **Port Visibility, Public**, and send them the address. Set it back to Private afterwards.
6. Stop the Codespace when you are done (**Codespaces** page, **Stop**); delete it when you no longer need it, to keep within the free storage.

The local, fully self-hosted setup is described in "Run it yourself" above; the Codespace uses the hosted models only to be fast on a small cloud machine.

## Adapting it to another company

The engine is generic; everything company-specific (name, languages, teams, users and groups, test questions) lives in one folder, `companies/<id>/`, picked with `COMPANY=<id>` in `.env`. Each client gets its own deployment: its own database, Drive folder and model server, so one client's documents can never appear in another's answers. See [ADAPTING.md](ADAPTING.md) for the steps and the questions to ask a company first.

## Honest limits

- **Fictional data and a small corpus:** 30 documents (75 passages). With thousands of documents, search gets harder and the test questions must grow with it.
- **One Google account:** people and groups are simulated from folders. Real deployments read Google Groups through a service account.
- **Tuned on its own test set:** the corrective loop's prompts were adjusted while looking at the same 40 questions, so its score is optimistic. A new company needs fresh questions written by its experts.
- **Small local models:** the 3B answer model is the weak link (it sometimes leaves facts out or misreads a table row), and the 7B judge is noisy. A GPU server with larger models would improve both.
- **Speed:** about 2 minutes per answer on a 4-core laptop CPU with the corrective loop. On a GPU server the same pipeline answers in seconds.

## Versions used

Python 3.13, uv 0.11, Ollama 0.32, PostgreSQL 16 with pgvector 0.8.7, google-api-python-client 2.202, sentence-transformers 6.3 (BGE-M3, bge-reranker-v2-m3), torch 2.15 (CPU), llama-index-core 0.14, LangGraph 1.2, RAGAS 0.4.4, Streamlit 1.67, Qwen2.5 Instruct 3B and 7B (Q4_K_M).

## Files

| File | What it is |
|---|---|
| [EVAL_RESULTS.md](EVAL_RESULTS.md) | Every measurement, stage by stage, with what helped and what did not |
| [ADAPTING.md](ADAPTING.md) | How to set it up for another company |
| `config.yaml` | All settings: passage size, search steps on or off, models |
