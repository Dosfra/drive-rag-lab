#!/usr/bin/env bash
# Runs once, when the Codespace is created (10 to 15 minutes): installs the Python packages,
# loads the ready-made demo documents into the database and downloads the two search models.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
python -m pip install --quiet --user uv==0.11.32
uv sync
[ -f .env ] || cp .devcontainer/codespace.env .env
echo "Waiting for the database..."
for i in $(seq 1 60); do uv run python -c "from src import store; store.connect()" >/dev/null 2>&1 && break; sleep 2; done
uv run python scripts/demo_data.py load
uv run python scripts/download_models.py
uv cache clean >/dev/null 2>&1 || true  # frees about 2 GB of the free Codespaces storage
echo "Setup done. The demo app starts in the terminal; open it from the Ports tab (port 8501)."
