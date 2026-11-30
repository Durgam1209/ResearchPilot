#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
PYTHON_BIN="$BACKEND_DIR/.venv/bin/python"
ALEMBIC_BIN="$BACKEND_DIR/.venv/bin/alembic"
CHECK_ONLY=0

if [[ "${1:-}" == "--check" ]]; then
  CHECK_ONLY=1
fi

export PATH="$HOME/.local/bin:$PATH"

if [[ ! -x "$PYTHON_BIN" ]]; then
  echo "[ERROR] Backend virtualenv python not found at $PYTHON_BIN" >&2
  exit 1
fi
if ! command -v npm >/dev/null 2>&1; then
  echo "[ERROR] npm not found on PATH ($PATH)" >&2
  exit 1
fi

if [[ "$CHECK_ONLY" == "1" ]]; then
  echo "[OK] Launcher preflight passed (ROOT=$ROOT_DIR, PYTHON=$PYTHON_BIN, NPM=$(command -v npm))"
  exit 0
fi

PIDS=()
cleanup() {
  echo ""
  echo "[ResearchPilot] Shutting down local services..."
  for pid in "${PIDS[@]:-}"; do
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
    fi
  done
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# 1. Start Ollama if installed and not already serving on 11434
if command -v ollama >/dev/null 2>&1; then
  if ! curl -sf http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
    echo "[ResearchPilot] Starting Ollama daemon..."
    ollama serve >/tmp/researchpilot_ollama.log 2>&1 &
    PIDS+=("$!")
    sleep 2
  else
    echo "[ResearchPilot] Ollama already active on 127.0.0.1:11434"
  fi
fi

# 2. Apply database migrations cleanly
echo "[ResearchPilot] Applying Alembic migrations..."
(cd "$BACKEND_DIR" && "$ALEMBIC_BIN" upgrade head)

# 3. Start FastAPI backend
echo "[ResearchPilot] Starting FastAPI on http://0.0.0.0:8000 ..."
(cd "$BACKEND_DIR" && exec "$PYTHON_BIN" -m uvicorn app.main:app --host 0.0.0.0 --port 8000) &
PIDS+=("$!")

# 4. Start SQLite persistent background worker
echo "[ResearchPilot] Starting SQLite background worker..."
(cd "$BACKEND_DIR" && exec "$PYTHON_BIN" -m app.workers.runner --poll-seconds 2) &
PIDS+=("$!")

# 5. Start Vite frontend
echo "[ResearchPilot] Starting Vite frontend on http://localhost:5173 ..."
(cd "$FRONTEND_DIR" && exec npm run dev -- --host 0.0.0.0 --port 5173 --strictPort) &
PIDS+=("$!")

echo "[ResearchPilot] Workspace ready at http://localhost:5173 (Ctrl+C to stop)."
wait
