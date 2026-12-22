#!/usr/bin/env bash
# Genera los certificados si faltan, levanta los dos servicios, corre el
# cliente y los apaga al terminar.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -f certs/ca.crt ]; then
  ./generar_certs.sh
  echo
fi

python3 inventory_service.py >inventory.log 2>&1 &
INVENTORY_PID=$!
python3 orders_service.py >orders.log 2>&1 &
ORDERS_PID=$!
trap 'kill "$INVENTORY_PID" "$ORDERS_PID" 2>/dev/null || true' EXIT

wait_for_port() {
  for _ in $(seq 1 50); do
    if (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; then return 0; fi
    sleep 0.1
  done
  echo "El servicio en el puerto $1 no arrancó. Revisa $2" >&2
  exit 1
}
wait_for_port 8443 inventory.log
wait_for_port 8080 orders.log

python3 client.py

echo
echo "==> Lo que registró inventory (inventory.log)"
cat inventory.log
