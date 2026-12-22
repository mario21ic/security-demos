#!/usr/bin/env bash
# Levanta los tres microservicios en local, ejecuta client_demo.py y los detiene.
# Requiere: pip install -r requirements.txt
set -euo pipefail
cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"
LOG_DIR="$(mktemp -d)"
pids=()

cleanup() {
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
}
trap cleanup EXIT

start() { # nombre módulo
  "$PYTHON" -m "$2" >"$LOG_DIR/$1.log" 2>&1 &
  pids+=("$!")
}

wait_for() { # url
  for _ in $(seq 1 50); do
    if "$PYTHON" -c "import requests,sys; sys.exit(0 if requests.get('$1', timeout=1).ok else 1)" 2>/dev/null; then
      return 0
    fi
    sleep 0.2
  done
  echo "No responde: $1 (logs en $LOG_DIR)" >&2
  return 1
}

start auth-server auth_server.app
wait_for http://localhost:9000/health
start inventory-service inventory_service.app
start orders-service orders_service.app
wait_for http://localhost:8002/health
wait_for http://localhost:8001/health

"$PYTHON" client_demo.py
