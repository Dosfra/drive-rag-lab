"""Run the corrective loop on a few questions and print what it did, step by step.

  uv run python scripts/try_graph.py X03 C03 D10       (golden question ids)
  uv run python scripts/try_graph.py --followup        (the multi-turn check)
"""

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import ROOT, store  # noqa: E402
from src.answer import format_answer  # noqa: E402
from src.evaluate import load_golden  # noqa: E402
from src.graph import ask  # noqa: E402

config = yaml.safe_load((ROOT / "config.yaml").read_text())
conn = store.connect()


def show(out):
    for step in out["steps"]:
        print("   -", step)
    if "-v" in sys.argv:
        print("   checker said:", out["check"].get("raw"))
        print("   passages:", [c["title"] + " #" + str(c.get("chunk_index")) for c in out["chunks"]])
    print("   =>", format_answer(out).replace("\n", "\n      "))
    print(f"   ({out['latency_ms'] / 1000:.0f} s)\n", flush=True)


if "--followup" in sys.argv:
    first = "Quelle est la température maximale pour stocker les produits surgelés ?"
    out1 = ask(conn, first, "lea", config)
    print("Q1 (lea):", first); show(out1)
    history = [{"role": "user", "text": first}, {"role": "assistant", "text": out1["answer"]}]
    follow = "Et pour les produits frais ?"
    print("Q2 (lea):", follow); show(ask(conn, follow, "lea", config, history))
else:
    golden = {q["id"]: q for q in load_golden()}
    for arg in [a for a in sys.argv[1:] if not a.startswith("-")]:
        qid, _, user = arg.partition(":")
        q = golden[qid]
        user = user or q["asked_by"]
        print(f"{qid} ({user}): {q['question']}\n   expected: {q['expected_answer']}")
        show(ask(conn, q["question"], user, config))
