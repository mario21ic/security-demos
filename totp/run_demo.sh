#!/usr/bin/env bash
# Levanta la app, ejecuta el cliente y la detiene al terminar.
# Los argumentos se pasan al cliente: ./run_demo.sh --manual
set -euo pipefail
cd "$(dirname "$0")"

python3 app.py >app.log 2>&1 &
APP_PID=$!
trap 'kill "$APP_PID" 2>/dev/null || true' EXIT

for _ in $(seq 1 50); do
  if (exec 3<>"/dev/tcp/127.0.0.1/5010") 2>/dev/null; then
    python3 client.py "$@"
    exit $?
  fi
  sleep 0.1
done
echo "La app no arrancó en el puerto 5010. Revisa app.log" >&2
exit 1
