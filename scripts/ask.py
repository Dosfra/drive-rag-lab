"""Ask one question as one user and print the answer with its sources.

  uv run python scripts/ask.py lea "Que faire en cas d'alerte ALR-204 ?"
"""

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import ROOT, store  # noqa: E402
from src.answer import answer, format_answer  # noqa: E402

config = yaml.safe_load((ROOT / "config.yaml").read_text())
out = answer(store.connect(), sys.argv[2], sys.argv[1], config)
print(format_answer(out))
print(f"\n({out['llm'].provider} {out['llm'].model}, {out['latency_ms'] / 1000:.1f}s, "
      f"{'REFUSED' if out['refused'] else str(len(out['sources'])) + ' source(s) cited'})")
