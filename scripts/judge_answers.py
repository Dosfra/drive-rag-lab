"""Score saved answers with RAGAS 0.4 (faithfulness, answer relevancy) using a LOCAL judge model.

  - faithfulness: share of the answer's claims that are supported by the retrieved passages
    (1.0 = everything it says is backed by the sources; low = it invented or mixed things up)
  - answer relevancy: does the answer address the question? (the judge writes questions the answer
    would fit, and we compare them to the real question with BGE-M3 similarity)

Judge: Qwen2.5 7B through Ollama's local OpenAI-compatible endpoint (free, nothing leaves the machine).
It is larger than the 3B model that writes the answers, so the answer model does not grade itself.
Small local judges are less reliable than large cloud judges: treat the scores as indicative.

Only the 32 answerable questions are scored: refusals are checked separately (refusal and leak tests).

  uv run python scripts/judge_answers.py eval/results/answers_4.json
"""

import json
import sys
import time
from pathlib import Path

from openai import OpenAI

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import src  # noqa: E402,F401  (sets the local model cache)

from ragas.embeddings import HuggingFaceEmbeddings  # noqa: E402
from ragas.llms import llm_factory  # noqa: E402
from ragas.metrics.collections import AnswerRelevancy, Faithfulness  # noqa: E402

JUDGE = "qwen2.5-7b-judge"
path = Path(sys.argv[1])
limit = int(sys.argv[2]) if len(sys.argv) > 2 else None  # optional: score only the first N (smoke test)
data = json.loads(path.read_text())

llm = llm_factory(JUDGE, provider="openai", client=OpenAI(base_url="http://localhost:11434/v1", api_key="local"))
embeddings = HuggingFaceEmbeddings(model="BAAI/bge-m3", device="cpu")
faithfulness = Faithfulness(llm=llm)
relevancy = AnswerRelevancy(llm=llm, embeddings=embeddings, strictness=1)

scored = []
for row in data["rows"]:
    if row["must_refuse"]:
        continue
    if limit is None and "faithfulness" in row and row.get("judge_error") is None:  # already scored: resume
        scored.append(row)
        continue
    if limit is not None and len(scored) >= limit:
        break
    t0 = time.time()
    try:
        f = faithfulness.score(user_input=row["question"], response=row["answer"], retrieved_contexts=row["contexts"]).value
    except Exception as e:  # a small judge sometimes returns malformed output: record it, do not crash
        f, row["judge_error"] = None, f"faithfulness: {e}"[:200]
    try:
        r = relevancy.score(user_input=row["question"], response=row["answer"]).value
    except Exception as e:
        r, row["judge_error"] = None, f"relevancy: {e}"[:200]
    row["faithfulness"], row["answer_relevancy"] = f, r
    scored.append(row)
    if limit is None:  # save after every question, so a stopped run keeps its progress
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    print(f"{row['id']} faithfulness {f if f is None else round(f, 2)} relevancy {r if r is None else round(r, 2)} "
          f"({time.time() - t0:.0f}s)", flush=True)


def mean(key):
    values = [r[key] for r in scored if r.get(key) is not None]
    return (sum(values) / len(values), len(values)) if values else (None, 0)


f_mean, f_n = mean("faithfulness")
r_mean, r_n = mean("answer_relevancy")
data["summary"].update({"judge": JUDGE, "faithfulness": f_mean, "faithfulness_n": f_n,
                        "answer_relevancy": r_mean, "answer_relevancy_n": r_n})
if limit is None:  # a smoke test never overwrites the saved results
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
print(json.dumps({k: data["summary"][k] for k in ("judge", "faithfulness", "faithfulness_n",
                                                    "answer_relevancy", "answer_relevancy_n")}, indent=2))
