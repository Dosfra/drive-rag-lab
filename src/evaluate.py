"""Measure retrieval quality against the company's test questions (companies/<id>/golden.jsonl).

Metrics (only on questions that have expected sources: direct, synonym, exact code,
cross-lingual, multi-chunk = 32 questions):
  - hit rate at 5: share of questions where an expected document is in the top 5 chunks
  - MRR (mean reciprocal rank): 1 / position of the first correct chunk, averaged (1.0 = always first)
  - recall at 10: share of the expected documents found in the top 10 chunks (matters for multi-chunk)
Permission check (the 4 permission questions): a restricted document in the top 10 of a user who
may not read it counts as a leak. Must be 0.

  uv run python -m src.evaluate "1. Vector only"
"""

import json
import sys
import time
from pathlib import Path

import yaml

from src import ROOT, store
from src.company import GOLDEN_FILE
from src.retrieve import retrieve

GOLDEN = GOLDEN_FILE  # companies/<id>/golden.jsonl
RESULTS = ROOT / "eval" / "results"


def load_golden() -> list[dict]:
    return [json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines() if line.strip()]


def score_question(q: dict, titles: list[str]) -> dict:
    expected = set(q["expected_sources"])
    good = expected | set(q.get("also_acceptable", []))  # any document that contains the answer
    first = next((i + 1 for i, t in enumerate(titles[:10]) if t in good), None)
    return {
        "hit5": any(t in good for t in titles[:5]),
        "rr": 1 / first if first else 0.0,
        "recall10": len(expected & set(titles[:10])) / len(expected),
        "first_rank": first,
    }


def run(version: str, config: dict) -> dict:
    conn = store.connect()
    golden = load_golden()
    retrieve(conn, "warm-up: load the models before timing", golden[0]["asked_by"], config, k=10)  # not counted
    rows, latencies, leaks = [], [], []
    for q in golden:
        t0 = time.perf_counter()
        hits = retrieve(conn, q["question"], q["asked_by"], config, k=10)
        latencies.append((time.perf_counter() - t0) * 1000)
        titles = [h["title"] for h in hits]
        row = {"id": q["id"], "type": q["type"], "question": q["question"], "retrieved": titles}
        if q["expected_sources"]:
            row.update(score_question(q, titles))
            for old in q.get("avoid_sources", []):
                row["outdated_rank"] = titles.index(old) + 1 if old in titles else None
        for restricted in q.get("restricted_sources", []):
            if restricted in titles:
                leaks.append(f"{q['id']}: {restricted} retrieved for {q['asked_by']}")
        rows.append(row)

    scored = [r for r in rows if "hit5" in r]
    summary = {
        "version": version,
        "n_scored": len(scored),
        "hit_rate_5": sum(r["hit5"] for r in scored) / len(scored),
        "mrr": sum(r["rr"] for r in scored) / len(scored),
        "recall_10": sum(r["recall10"] for r in scored) / len(scored),
        "retrieval_leaks": len(leaks),
        "avg_retrieval_ms": sum(latencies) / len(latencies),
        "by_type": {},
    }
    for qtype in dict.fromkeys(r["type"] for r in scored):
        sub = [r for r in scored if r["type"] == qtype]
        summary["by_type"][qtype] = {
            "n": len(sub),
            "hit_rate_5": sum(r["hit5"] for r in sub) / len(sub),
            "mrr": sum(r["rr"] for r in sub) / len(sub),
            "recall_10": sum(r["recall10"] for r in sub) / len(sub),
        }
    RESULTS.mkdir(parents=True, exist_ok=True)
    slug = version.split(".")[0].strip()
    (RESULTS / f"retrieval_{slug}.json").write_text(
        json.dumps({"summary": summary, "questions": rows, "leaks": leaks}, ensure_ascii=False, indent=2, default=str))
    return {"summary": summary, "questions": rows, "leaks": leaks}


def print_report(result: dict) -> None:
    s = result["summary"]
    print(f"\n{s['version']}: hit@5 {s['hit_rate_5']:.2f} | MRR {s['mrr']:.2f} | recall@10 {s['recall_10']:.2f} | "
          f"leaks {s['retrieval_leaks']} | avg retrieval {s['avg_retrieval_ms']:.0f} ms  ({s['n_scored']} questions)")
    print("\n| Type | n | Hit@5 | MRR | Recall@10 |\n|---|---|---|---|---|")
    for t, m in s["by_type"].items():
        print(f"| {t} | {m['n']} | {m['hit_rate_5']:.2f} | {m['mrr']:.2f} | {m['recall_10']:.2f} |")
    misses = [r for r in result["questions"] if "hit5" in r and (not r["hit5"] or r["first_rank"] != 1)]
    print("\nNot ranked first:")
    for r in misses:
        print(f"  {r['id']} ({r['type']}) first correct at rank {r['first_rank']}: {r['question']}")
        print(f"      top 3: {r['retrieved'][:3]}")
    for r in result["questions"]:
        if "outdated_rank" in r:
            print(f"  freshness {r['id']}: current version at rank {r['first_rank']}, outdated v2 at rank {r['outdated_rank']}")
    for leak in result["leaks"]:
        print("  LEAK:", leak)


if __name__ == "__main__":
    config = yaml.safe_load((ROOT / "config.yaml").read_text())
    print_report(run(sys.argv[1] if len(sys.argv) > 1 else "current", config))
