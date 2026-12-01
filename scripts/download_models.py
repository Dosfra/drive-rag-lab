"""Download the two local search models once (about 4.5 GB): BGE-M3 (embeddings) and
bge-reranker-v2-m3 (reranker). After this, the app runs without calling Hugging Face.

  uv run python scripts/download_models.py
"""

import os
import sys
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "0"  # src/ forces offline mode at runtime; this script is the one that downloads
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import yaml  # noqa: E402

from src import ROOT  # noqa: E402  (sets HF_HOME to the project's model folder: import it before huggingface_hub)
from huggingface_hub import snapshot_download  # noqa: E402

models = yaml.safe_load((ROOT / "config.yaml").read_text())["models"]
for name in (models["embedding"], models["reranker"]):
    # only the files the app loads (BGE-M3 also ships an ONNX copy we do not need)
    path = snapshot_download(name, allow_patterns=["*.json", "*.txt", "*.model", "*.bin", "*.safetensors", "1_Pooling/*"],
                             ignore_patterns=["onnx/*"])
    print(f"{name}: ready in {path}")
