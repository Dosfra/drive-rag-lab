# Drive RAG Lab

A permission-aware, multilingual question-answering assistant over a Google Drive folder. It answers employees' questions from the documents they are allowed to open, cites its sources (title, folder, date, Drive link), and says "I don't know" when the documents do not contain the answer.

It runs entirely on your own machine with open models (no paid API, no document leaves the computer), or, for a fast demo, with free hosted open models. All data is fictional: the documents belong to "NordFroid Logistique", an invented cold-chain logistics company, and every person, figure and code in them is made up.

> **About this repository:** this is the public overview of the project: what it does, how it is designed and how it performs. The source code is kept private. A full code walkthrough is available on request.

## Watch it

[A 2-minute demo video](docs/demo.mp4), in real time with no cuts: a team leader asks three questions (one answered from a Dutch document), is refused a salary question she may not see, and an HR colleague gets the answer.

## The problem

- Employees search shared drives by hand, and the answer is often buried in a procedure, a contract or a spreadsheet.
- Documents come in several languages (here French, English and Dutch).
- Not everyone may see everything: salary grids and management notes are restricted.

A search assistant is only useful if it is right, says where the answer comes from, and never shows a restricted file to the wrong person.

## How it works

```mermaid
flowchart LR
    subgraph Indexing["Indexing (once, then only changed files)"]
        D[Google Drive folder<br/>All, Operations, HR, Management] -->|read-only API| S[Sync<br/>files + permissions]
        S --> P[Parse<br/>text, headings, tables]
        P --> C[Chunk<br/>passages + one context line each]
        C --> E[Embed<br/>multilingual vectors]
        E --> DB[(Postgres<br/>pgvector + full-text<br/>+ allowed groups)]
    end
    subgraph Answering["Answering (corrective loop)"]
        Q[Question + user] --> R[Rewrite follow-up<br/>as a full question]
        R --> V[Vector search]
        R --> K[Keyword search]
        V --> F[Fusion]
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
| Drive access | Google Drive API, read-only scope | The app never changes Drive |
| Parsing | Docs, Sheets and PDFs, keeping headings and tables | Free, local, keeps the structure that answers depend on |
| Chunking | Passages split on headings, each with one context line written by a local model | Keeps sections whole and tells search what each passage is about |
| Embeddings | BGE-M3, local | Open model, 100+ languages: a French question finds a Dutch document |
| Search | Postgres with pgvector (meaning) and full-text search (exact words and codes), merged | One database for vectors, keywords and permissions |
| Reranker | bge-reranker-v2-m3, local | Reads question and passage together, across languages |
| Answer models | Small local open models by default; larger hosted open models for the fast demo | Self-hostable by default; one setting swaps the models |
| Corrective loop | LangGraph: reword and retry search once, check every sentence, rewrite once, else "I don't know" | Fixes the model's mistakes before the user sees them |
| Interface | Streamlit chat with a user picker and a "How I found this" panel | Shows the sources, scores and the steps behind each answer |

## How permissions work

A user must never get an answer drawn from a file they cannot open.

1. **At sync time**, each file's Drive permissions are read and stored on every passage, together with its folder's group (`All`, `Operations`, `HR`, `Management`). Three fictional users are simulated: Léa in operations, Marc in HR, Sofia in management.
2. **At question time**, the permission filter runs inside the database query itself. A restricted passage is never returned, so it never reaches the reranker, the answer model or the screen.
3. **In the interface**, the "How I found this" panel shows how many passages the filter removed, as a count only, never their content. Switching user starts a new conversation.
4. **Tested:** all 40 test questions asked as all 3 users, checking every passage returned by every search step (11,842 passages): **0 leaks**. Users who must not see an answer are refused 8/8; users who may see it get it 4/4.

## Results

Measured on 40 test questions written with the corpus: 10 direct, 6 synonym, 6 exact code, 5 cross-lingual, 5 multi-passage, 4 permission and 4 unanswerable. Search metrics use the 32 questions that have a source. Rows 1 to 5 ran on a 4-core CPU without a GPU; row 6 swaps only the answer models for larger hosted open models.

| Version | Hit rate at 5 | MRR | Recall at 10 | Faithfulness | Answer relevancy | Leaks | Avg latency |
|---|---|---|---|---|---|---|---|
| 1. Vector only | 0.97 | 0.94 | 0.97 | 0.84 | 0.80 | 0 | 21 s |
| 2. + Hybrid search | 0.91 | 0.86 | 0.98 | not measured | not measured | 0 | 0.2 s search |
| 3. + Rerank | 1.00 | 0.94 | 1.00 | not measured | not measured | 0 | 9.8 s search |
| 4. + Contextual retrieval | 1.00 | 0.95 | 1.00 | 0.69 | 0.85 | 0 | 26 s |
| 5. + Corrective loop | 0.97 | 0.93 | 0.97 | 0.80 | 0.78 | 0 | 94 s |
| 6. Same loop, hosted open models | 1.00 | 0.95 | 1.00 | 0.88 | 0.81 | 0 | 17 s |

- **Hit rate at 5:** share of questions with a correct document in the top 5. **MRR:** how high the first correct document ranks (1.0 = always first). **Recall at 10:** share of all needed documents found in the top 10.
- **Faithfulness** and **answer relevancy** are RAGAS scores graded by a local 7B model: indicative only, as that judge is noisy.
- **Correct answers, checked by hand against the answer key:** 25/32 (version 1), 25/32 (version 4), 29/32 (version 5, in two separate runs), **32/32 (version 6)**. Unanswerable questions refused 4/4 in every version.

What each step did, in one line each:
1. Vector search alone is already strong on a small corpus.
2. Keyword search helped synonyms and codes but hurt cross-lingual questions.
3. The reranker repaired that: every question has a correct document in its top 5.
4. Context lines gave a small gain on top of the reranker and a clear one without it.
5. The corrective loop did not change search; it fixed wrong answers (25 to 29 correct out of 32).
6. The same loop with larger open models answered all 32 correctly, about 6 times faster than the local CPU. These models have open weights, so a company can host them on its own GPU server.

## Adapting it to another company

The engine is generic. Everything company-specific (name, languages, teams, users and groups, test questions) lives in one company profile, and each client gets its own deployment: its own database, Drive folder and model server, so one client's documents can never appear in another's answers.

## Honest limits

- **Fictional data and a small corpus:** 30 documents (75 passages). With thousands of documents, search gets harder and the test questions must grow with it.
- **One Google account:** people and groups are simulated from folders. Real deployments read Google Groups through a service account.
- **Tuned on its own test set:** the corrective loop's prompts were adjusted while looking at the same 40 questions, so its score is optimistic. A new company needs fresh questions written by its experts.
- **Small local models:** the small answer model is the weak link, and the local judge is noisy. A GPU server with larger models improves both.

## Code access

The source code is private. If you are evaluating this work for a project or a role, I am happy to walk you through the code, the evaluation scripts and the design decisions on a call.

Built by Frank Dosu: [frankdosu.com](https://frankdosu.com)

Copyright (c) 2026 Frank Dosu. All rights reserved.
