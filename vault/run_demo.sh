#!/usr/bin/env bash
# Levanta Vault y PostgreSQL, espera a que Vault quede configurado y corre la demo.
# El entorno se queda levantado para seguir probando a mano.
set -euo pipefail
cd "$(dirname "$0")"

docker compose up -d postgres vault
# vault-init configura Vault y termina; si falla, el script se detiene aquí.
docker compose run --rm vault-init

python3 demo.py

echo
echo "El entorno sigue levantado. Para apagarlo: docker compose down"
