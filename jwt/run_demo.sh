#!/usr/bin/env bash
# Levanta las dos apps, ejecuta el cliente y las detiene al terminar.
set -euo pipefail
cd "$(dirname "$0")"

python3 auth_service.py >auth.log 2>&1 &
AUTH_PID=$!
python3 orders_service.py >orders.log 2>&1 &
ORDERS_PID=$!
trap 'kill "$AUTH_PID" "$ORDERS_PID" 2>/dev/null || true' EXIT

wait_for_port() {
  for _ in $(seq 1 50); do
    if (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; then return 0; fi
    sleep 0.1
  done
  echo "La app en el puerto $1 no arrancó. Revisa $2" >&2
  exit 1
}
wait_for_port 5001 auth.log
wait_for_port 5002 orders.log

python3 client.py
