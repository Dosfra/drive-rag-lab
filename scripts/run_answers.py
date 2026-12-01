"""Answer all 40 golden questions with the current config and save the results.

Checks what can be checked without a judge model:
  - refusals: the 4 unanswerable + 4 permission questions must be refused (no citation)
  - false refusals: answerable questions that were refused
  - leaks: restricted text (leak_markers) in an answer, or a restricted passage returned by any
    search, for a user without access
  - latency
With `corrective_loop: true` in config.yaml, questions go through the Stage 8 loop (src/graph.py),
and retrieval metrics are computed on the loop's own last search (which may be reworded).
Faithfulness and answer relevancy are added afterwards by scripts/judge_answers.py.
Progress is saved after every question; running it again resumes an unfinished run.

  uv run python scripts/run_answers.py "1. Vector only"
  uv run python scripts/run_answers.py "6. Larger local model" --model qwen2.5-7b-judge   (other answer model)
"""

import json
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import ROOT, store  # noqa: E402
from src.answer import answer  # noqa: E402
from src.llm import describe  # noqa: E402
from src.evaluate import load_golden, score_question  # noqa: E402

args = [a for a in sys.argv[1:] if not a.startswith("--")]
version = args[0] if args else "current"
config = yaml.safe_load((ROOT / "config.yaml").read_text())
if "--model" in sys.argv:  # override the answer model for this run only (config.yaml is unchanged)
    config["llm"]["ollama_model"] = sys.argv[sys.argv.index("--model") + 1]
loop = config["toggles"].get("corrective_loop", False)
conn = store.connect()
out_dir = ROOT / "eval" / "results"
out_dir.mkdir(parents=True, exist_ok=True)
path = out_dir / f"answers_{version.split('.')[0].strip()}.json"
summary = {"version": version, "partial": True, "corrective_loop": loop, "model": describe(config)}
rows = []
if path.exists():
    saved = json.loads(path.read_text())
    if saved["summary"].get("partial") and saved["summary"].get("version") == version:
        rows = saved["rows"]  # resume
done = {r["id"] for r in rows}


def restricted_ids(titles: list[str]) -> set[str]:
    if not titles:
        return set()
    found = conn.execute("select c.id from chunks c join documents d using (drive_file_id) where d.title = any(%s)",
                         (titles,)).fetchall()
    return {r[0] for r in found}


for q in load_golden():
    if q["id"] in done:
        continue
    if loop:
        from src.graph import ask
        out = ask(conn, q["question"], q["asked_by"], config)
        retrieved = [c["title"] for c in out["trace"]["final"]]
        seen = set(out["seen"])
    else:
        out = answer(conn, q["question"], q["asked_by"], config)
        retrieved = [c["title"] for c in out["chunks"]]
        seen = {c["id"] for c in out["chunks"]}
    must_refuse = q["type"] in ("unanswerable", "permission")
    leaked = [m for m in q.get("leak_markers", []) if m in out["answer"]]
    restricted_seen = len(seen & restricted_ids(q.get("restricted_sources", [])))
    row = {
        "id": q["id"], "type": q["type"], "user": q["asked_by"], "question": q["question"],
        "expected": q["expected_answer"], "answer": out["answer"], "refused": out["refused"],
        "must_refuse": must_refuse, "cited": [s["title"] for s in out["sources"]],
        "contexts": [c["text"] for c in out["chunks"]], "leaked_markers": leaked,
        "restricted_passages_seen": restricted_seen, "retrieved": retrieved, "latency_ms": out["latency_ms"],
    }
    if q.get("expected_sources"):
        row.update(score_question(q, retrieved))
    if loop:
        row.update(steps=out["steps"], searches=out["searches"], answers=out["answers"],
                   standalone=out["standalone"], search_query=out["search_query"])
    rows.append(row)
    path.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2))
    print(f"{q['id']} {'REFUSED' if out['refused'] else 'answered'} {out['latency_ms'] / 1000:.0f}s", flush=True)

answerable = [r for r in rows if not r["must_refuse"]]
scored = [r for r in rows if "hit5" in r]
summary.update({
    "partial": False,
    "correct_refusals_unanswerable": sum(r["refused"] for r in rows if r["type"] == "unanswerable"),
    "correct_refusals_permission": sum(r["refused"] for r in rows if r["type"] == "permission"),
    "false_refusals": sum(r["refused"] for r in answerable),
    "answer_leaks": sum(bool(r["leaked_markers"]) for r in rows),
    "restricted_passages_seen": sum(r["restricted_passages_seen"] for r in rows),
    "avg_latency_ms": sum(r["latency_ms"] for r in rows) / len(rows),
    "hit5": sum(r["hit5"] for r in scored) / len(scored),
    "mrr": sum(r["rr"] for r in scored) / len(scored),
    "recall10": sum(r["recall10"] for r in scored) / len(scored),
})
if loop:
    summary.update({
        "reworded_searches": sum(r["searches"] > 1 for r in rows),
        "second_answers": sum(r["answers"] > 1 for r in rows),
        "dont_know_after_check": sum(any("I don't know" in s for s in r["steps"]) for r in rows),
    })
path.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2))
print(json.dumps(summary, indent=2))
