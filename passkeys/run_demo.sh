#!/usr/bin/env bash
# Levanta el servidor, ejecuta client_demo.py y lo detiene.
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8000}"
export PORT BASE_URL="http://localhost:${PORT}"

python app.py >server.log 2>&1 &
SERVER_PID=$!
trap 'kill "$SERVER_PID" 2>/dev/null || true' EXIT

for _ in $(seq 1 50); do
  curl -sf "${BASE_URL}/" >/dev/null && break
  sleep 0.1
done

python client_demo.py
