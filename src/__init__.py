"""Shared setup for every module: load .env and point Hugging Face at the local model cache."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
os.environ["HF_HOME"] = str(ROOT / os.getenv("HF_HOME", ".cache/hf"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")  # models are already downloaded: never call the Hub at runtime
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
