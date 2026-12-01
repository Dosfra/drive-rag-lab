#!/usr/bin/env bash
# Start Ollama and register the local model. Safe to run any number of times.
# On a normal computer, install Ollama from https://ollama.com and run: ollama serve
# On the cloud machine used to build this project, Ollama is the conda-forge CPU build in /opt/ollama.
set -euo pipefail
cd "$(dirname "$0")/.."
OLLAMA=${OLLAMA:-$(command -v ollama || echo /opt/ollama/run.sh)}
export OLLAMA_MODELS=${OLLAMA_MODELS:-$PWD/.cache/ollama}

if ! curl -s http://localhost:11434/api/version >/dev/null; then
  mkdir -p "$OLLAMA_MODELS"
  nohup "$OLLAMA" serve > "$OLLAMA_MODELS/server.log" 2>&1 &
  until curl -s http://localhost:11434/api/version >/dev/null; do sleep 1; done
fi

if ! "$OLLAMA" list | grep -q qwen2.5-3b-local; then
  GGUF=$(HF_HOME=$PWD/.cache/hf uv run python -c "from huggingface_hub import hf_hub_download as d; print(d('Qwen/Qwen2.5-3B-Instruct-GGUF', 'qwen2.5-3b-instruct-q4_k_m.gguf'))")
  mkdir -p models
  printf 'FROM %s\nPARAMETER temperature 0\nPARAMETER num_ctx 8192\n' "$GGUF" > models/Modelfile.qwen2.5-3b
  "$OLLAMA" create qwen2.5-3b-local -f models/Modelfile.qwen2.5-3b
fi
# Larger model: checks answers (Stage 8) and grades them (RAGAS judge, Stage 7). About 4.7 GB.
if ! "$OLLAMA" list | grep -q qwen2.5-7b-judge; then
  GGUF=$(HF_HOME=$PWD/.cache/hf uv run python -c "from huggingface_hub import hf_hub_download as d; print(d('bartowski/Qwen2.5-7B-Instruct-GGUF', 'Qwen2.5-7B-Instruct-Q4_K_M.gguf'))")
  mkdir -p models
  printf 'FROM %s\nPARAMETER temperature 0\nPARAMETER num_ctx 8192\n' "$GGUF" > models/Modelfile.qwen2.5-7b
  "$OLLAMA" create qwen2.5-7b-judge -f models/Modelfile.qwen2.5-7b
fi
echo "Ollama ready:"
"$OLLAMA" list | grep -E "qwen2.5-(3b-local|7b-judge)" | awk '{print "  " $1, $3, $4}'
