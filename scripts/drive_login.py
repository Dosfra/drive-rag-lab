"""One-time Google sign-in.

  uv run python scripts/drive_login.py            -> prints the sign-in link
  uv run python scripts/drive_login.py "<url>"    -> saves the token
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.drive_sync import finish_login, start_login  # noqa: E402

if len(sys.argv) == 1:
    print(start_login())
else:
    finish_login(sys.argv[1])
    print("Signed in. Token saved to credentials/token.json")
