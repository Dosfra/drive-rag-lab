"""The active company profile: what changes from one company (or client) to another.

A profile is a folder companies/<id>/ with:
  company.yaml   name, description, languages, teams to suggest
  users.yaml     Drive folder -> group, and the demo users
  golden.jsonl   test questions for the evaluation
Pick it with COMPANY=<id> in .env (default: nordfroid). One deployment serves one company:
its own .env, its own database (DATABASE_URL) and its own Drive folder (DRIVE_ROOT_FOLDER_ID),
so one client's documents can never appear in another client's answers.
"""

import os
from functools import lru_cache

import yaml

from src import ROOT

COMPANY = os.getenv("COMPANY", "nordfroid")
DIR = ROOT / "companies" / COMPANY
USERS_FILE = DIR / "users.yaml"
GOLDEN_FILE = DIR / "golden.jsonl"

LANGUAGE_NAMES = {"fr": "French", "en": "English", "nl": "Dutch", "de": "German", "es": "Spanish",
                  "it": "Italian", "pt": "Portuguese"}


@lru_cache
def profile() -> dict:
    p = yaml.safe_load((DIR / "company.yaml").read_text(encoding="utf-8"))
    unknown = set(p["languages"]) - set(LANGUAGE_NAMES)
    if unknown:
        raise ValueError(f"Unsupported languages in {DIR / 'company.yaml'}: {unknown}")
    return p


def language_name(code: str | None = None) -> str:
    """English name of a language code; the company's main language when the code is unknown."""
    return LANGUAGE_NAMES.get(code or "", LANGUAGE_NAMES[profile()["main_language"]])


def languages_text() -> str:
    """'French, English or Dutch'"""
    names = [LANGUAGE_NAMES[c] for c in profile()["languages"]]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def teams_text() -> str:
    return ", ".join(profile()["teams"])
