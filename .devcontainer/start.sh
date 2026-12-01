#!/usr/bin/env bash
# Runs each time you open the Codespace: starts the demo app on port 8501.
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
if [ -z "${GROQ_API_KEY:-}" ]; then
  echo "GROQ_API_KEY is missing: add it in GitHub, Settings, Codespaces, Secrets, then restart the Codespace."
fi
if curl -s -o /dev/null http://localhost:8501; then
  echo "The demo app is already running: open the Ports tab, port 8501."
  exit 0
fi
echo "Waiting for the database..."
for i in $(seq 1 60); do uv run python -c "from src import store; store.connect()" >/dev/null 2>&1 && break; sleep 2; done
echo "Starting the demo app on port 8501 (open it from the Ports tab)..."
exec uv run streamlit run app.py --server.headless true --server.port 8501 \
  --server.enableCORS false --server.enableXsrfProtection false
