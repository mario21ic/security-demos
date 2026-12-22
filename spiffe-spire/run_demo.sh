#!/usr/bin/env bash
# Levanta SPIRE y los workloads, muestra la rotación de los SVID y corre las
# pruebas negativas. El entorno se queda levantado para seguir probando.
set -euo pipefail
cd "$(dirname "$0")"

titulo() { printf '\n\033[1m== %s ==\033[0m\n' "$1"; }

titulo "1. Levantar SPIRE Server, SPIRE Agent, orders e inventory"
docker compose up -d --build --wait spire-server spire-agent inventory orders

titulo "2. Lo que SPIRE sabe: las entradas de registro"
docker compose exec -T spire-server spire-server entry show \
  | grep -E 'SPIFFE ID|Selector|X509-SVID TTL' || true

titulo "3. Rotación de los SVID sin intervención"
python3 demo.py

titulo "4. billing: tiene identidad, pero inventory no lo autoriza (espera 403)"
docker compose --progress quiet run --rm --no-deps billing 2>&1 | grep -v 'level=' || true

titulo "5. intruso: nadie lo registró, así que SPIRE no le da identidad"
docker compose --progress quiet run --rm --no-deps -e SVID_ESPERA=10 intruso 2>&1 | grep -v 'level=' || true
echo "Y lo que anotó el agente:"
docker compose logs --no-log-prefix --since 30s spire-agent | grep 'No identity issued' | tail -n 1 || true

echo
echo "El entorno sigue levantado. Para apagarlo y borrar su estado:"
echo "  docker compose down -v"
