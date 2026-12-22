#!/usr/bin/env bash
# Levanta un TPM 2.0 emulado con swtpm, ejecuta main.py contra él y lo apaga.
# Uso: ./emulador.sh [puerto]
set -euo pipefail

PUERTO="${1:-2321}"
PUERTO_CTRL=$((PUERTO + 1))
DIR="$(cd "$(dirname "$0")" && pwd)"
ESTADO="$(mktemp -d /tmp/swtpm-demo.XXXXXX)"

for comando in swtpm tpm2_getcap python3; do
    if ! command -v "$comando" >/dev/null; then
        echo "Falta '$comando'. Instala: sudo apt install -y swtpm tpm2-tools" >&2
        exit 1
    fi
done

# TPM 2.0 por socket TCP. startup-clear hace el TPM2_Startup por nosotros
swtpm socket --tpm2 \
    --tpmstate "dir=$ESTADO" \
    --server "type=tcp,port=$PUERTO" \
    --ctrl "type=tcp,port=$PUERTO_CTRL" \
    --flags not-need-init,startup-clear &
SWTPM_PID=$!
trap 'kill "$SWTPM_PID" 2>/dev/null || true' EXIT

export TPM2TOOLS_TCTI="swtpm:host=127.0.0.1,port=$PUERTO"

# Esperamos a que el emulador responda
for _ in $(seq 1 50); do
    if tpm2_getcap properties-fixed >/dev/null 2>&1; then
        break
    fi
    if ! kill -0 "$SWTPM_PID" 2>/dev/null; then
        echo "swtpm no pudo iniciar (¿puerto $PUERTO ocupado?)" >&2
        exit 1
    fi
    sleep 0.1
done

echo "TPM emulado en $TPM2TOOLS_TCTI (estado en $ESTADO)"
python3 "$DIR/main.py"
