#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-3001}"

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
wait
