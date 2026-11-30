#!/bin/sh
set -e

# Start ollama server in background
ollama serve &

# Wait for server to be ready
for i in $(seq 1 30); do
  if ollama list >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

# Pull model(s) if configured.
# Backwards compatible: OLLAMA_MODEL (single) or OLLAMA_MODELS (comma-separated list).
PULL_LIST=""
if [ -n "$OLLAMA_MODELS" ]; then
  PULL_LIST="$OLLAMA_MODELS"
elif [ -n "$OLLAMA_MODEL" ]; then
  PULL_LIST="$OLLAMA_MODEL"
fi

if [ -n "$PULL_LIST" ]; then
  IFS=','
  for m in $PULL_LIST; do
    m=$(echo "$m" | tr -d '[:space:]')
    if [ -z "$m" ]; then
      continue
    fi
    echo "Pulling model: $m..."
    ollama pull "$m"
  done
fi

# Wait for background server
wait
