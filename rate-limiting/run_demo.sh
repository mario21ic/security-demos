#!/usr/bin/env bash
# Levanta la app, lanza el ataque de diccionario y la detiene al terminar.
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-5010}"
export PORT
export BASE_URL="http://127.0.0.1:$PORT"

python3 app.py >app.log 2>&1 &
APP_PID=$!
trap 'kill "$APP_PID" 2>/dev/null || true' EXIT

for _ in $(seq 1 50); do
  if (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null; then break; fi
  sleep 0.1
done
if ! (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null; then
  echo "La app en el puerto $PORT no arrancó. Revisa app.log" >&2
  exit 1
fi

python3 attack.py
