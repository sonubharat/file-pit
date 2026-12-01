#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-3001}"

# Bootstrap backend virtual environment on first run
if [ ! -x "$ROOT_DIR/backend/.venv/bin/python" ]; then
  echo "Setting up Python virtual environment..."
  PYTHON_BIN="$(command -v python3 || command -v python)"
  "$PYTHON_BIN" -m venv "$ROOT_DIR/backend/.venv"
  "$ROOT_DIR/backend/.venv/bin/python" -m pip install --upgrade pip
  "$ROOT_DIR/backend/.venv/bin/python" -m pip install -r "$ROOT_DIR/backend/requirements.txt"
fi

# Bootstrap frontend dependencies & production build on first run
if [ ! -d "$ROOT_DIR/frontend/node_modules" ]; then
  echo "Installing frontend dependencies..."
  (cd "$ROOT_DIR/frontend" && npm install)
fi

if [ ! -d "$ROOT_DIR/frontend/.next" ]; then
  echo "Building Next.js frontend..."
  (cd "$ROOT_DIR/frontend" && NEXT_PUBLIC_API_URL="http://127.0.0.1:$BACKEND_PORT" npm run build)
fi

cleanup() {
  trap - EXIT INT TERM
  kill 0 2>/dev/null || true
}
trap cleanup EXIT INT TERM

(
  cd "$ROOT_DIR/backend"
  ./.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port "$BACKEND_PORT"
) &

(
  cd "$ROOT_DIR/frontend"
  NEXT_PUBLIC_API_URL="http://127.0.0.1:$BACKEND_PORT" npm run start -- -H 127.0.0.1 -p "$FRONTEND_PORT"
) &

echo "Backend API: http://127.0.0.1:$BACKEND_PORT"
echo "Frontend UI: http://127.0.0.1:$FRONTEND_PORT"

# Open browser automatically on macOS/Linux if available
sleep 2
if command -v open >/dev/null 2>&1; then
  open "http://127.0.0.1:$FRONTEND_PORT"
elif command -v xdg-open >/dev/null 2>&1; then
  xdg-open "http://127.0.0.1:$FRONTEND_PORT"
fi

wait
