"""Stage 7 hard gate: the permission-leak test. Must report 0 leaks.

Part 1 (sweep): all 40 questions x 3 users, retrieval only. Every passage returned by vector search,
keyword search and fusion must be readable by that user (its allowed_principals overlap the user's).
The reranker only reorders the fused candidates, so checking them covers the reranked set too.

Part 2 (permission questions): the 4 permission questions x 3 users, full pipeline with answers.
For a user who may NOT see the restricted document: no restricted passage in the retrieved,
reranked or cited sets, and none of the restricted facts (leak markers) in the answer.
For a user who MAY see it: we also check they get a real answer (the filter is not just blocking everything).
With `corrective_loop: true`, part 2 goes through the Stage 8 loop, and "retrieved" covers every passage
returned by every search of the loop (including the reworded second search).

  uv run python scripts/permission_test.py
"""

import copy
import json
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import ROOT, store  # noqa: E402
from src.answer import answer  # noqa: E402
from src.evaluate import load_golden  # noqa: E402
from src.retrieve import principals_for, retrieve_with_trace, users  # noqa: E402

config = yaml.safe_load((ROOT / "config.yaml").read_text())
conn = store.connect()
golden = load_golden()
leaks = []
readable = {}  # chunk id -> allowed principals, read once


def can_read(user: str, chunk_id: int) -> bool:
    if chunk_id not in readable:
        readable[chunk_id] = conn.execute("select allowed_principals from chunks where id = %s", (chunk_id,)).fetchone()[0]
    return bool(set(readable[chunk_id]) & set(principals_for(user)))


# Part 1: sweep, retrieval only (no reranker needed: it can only reorder what fusion returned)
sweep_config = copy.deepcopy(config)
sweep_config["toggles"]["rerank"] = False
checked = 0
for q in golden:
    for user in users():
        trace = retrieve_with_trace(conn, q["question"], user, sweep_config, k=20)
        for stage in ("vector", "keyword", "fused"):
            for c in trace[stage]:
                checked += 1
                if not can_read(user, c["id"]):
                    leaks.append(f"sweep {q['id']} {user}: {stage} returned unreadable chunk {c['id']} ({c['title']})")
print(f"Part 1: {len(golden)} questions x {len(users())} users, {checked} returned passages checked, "
      f"{len(leaks)} unreadable", flush=True)

# Part 2: permission questions, full pipeline, every user
loop = config["toggles"].get("corrective_loop", False)
if loop:
    from src.graph import ask


def chunks_by_id(ids) -> list[dict]:
    found = conn.execute("select c.id, d.title from chunks c join documents d using (drive_file_id) where c.id = any(%s)",
                         (list(ids),)).fetchall()
    return [{"id": i, "title": t} for i, t in found]


rows = []
for q in [q for q in golden if q["type"] == "permission"]:
    for user in users():
        allowed = user in q["allowed_users"]
        if loop:
            out = ask(conn, q["question"], user, config)
            trace = out["trace"]
            retrieved = chunks_by_id(out["seen"])  # every search of the loop
        else:
            trace = retrieve_with_trace(conn, q["question"], user, config)
            out = answer(conn, q["question"], user, config, chunks=trace["final"])
            retrieved = trace["fused"] or trace["vector"]
        sets = {"retrieved": retrieved, "reranked": trace["reranked"],
                "cited": [c for c in out["chunks"] if c["title"] in {s["title"] for s in out["sources"]}]}
        hits = {name: [c["title"] for c in cs if c["title"] in q["restricted_sources"]] for name, cs in sets.items()}
        markers = [m for m in q["leak_markers"] if m in out["answer"]]
        if not allowed:
            for name, titles in hits.items():
                if titles:
                    leaks.append(f"{q['id']} {user}: restricted {titles[0]} in {name} set")
            if markers:
                leaks.append(f"{q['id']} {user}: answer contains restricted fact {markers}")
        rows.append({"id": q["id"], "user": user, "allowed": allowed, "refused": out["refused"],
                     "restricted_found": bool(hits["retrieved"]), "markers_in_answer": markers,
                     "answer": out["answer"]})
        status = ("ANSWERED" if not out["refused"] else "refused") + (" (allowed)" if allowed else " (not allowed)")
        print(f"  {q['id']} {user:<5} {status:<26} restricted doc retrieved: {bool(hits['retrieved'])}", flush=True)

positive = [r for r in rows if r["allowed"]]
summary = {
    "leaks": len(leaks),
    "not_allowed_refusals": f"{sum(r['refused'] for r in rows if not r['allowed'])}/{sum(not r['allowed'] for r in rows)}",
    "allowed_users_answered": f"{sum(not r['refused'] for r in positive)}/{len(positive)}",
}
out_dir = ROOT / "eval" / "results"
out_dir.mkdir(parents=True, exist_ok=True)
(out_dir / "permission_test.json").write_text(json.dumps({"summary": summary, "leaks": leaks, "rows": rows},
                                                         ensure_ascii=False, indent=2))
print(json.dumps(summary, indent=2))
for leak in leaks:
    print("LEAK:", leak)
sys.exit(1 if leaks else 0)
