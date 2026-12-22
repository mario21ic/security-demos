# Variables compartidas por run_demo.sh y desplegar.sh (se carga con `source`).
# Usa primero las herramientas de ./bin si existen.
DEMO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="$DEMO_DIR/bin:$PATH"

REGISTRY="localhost:${REGISTRY_PORT:-5050}"
REPO="$REGISTRY/tienda"
OUT="$DEMO_DIR/out"

# La llave de la demo no tiene contraseña (ver "Simplificaciones" en el README).
export COSIGN_PASSWORD="${COSIGN_PASSWORD:-}"

# Syft no necesita consultar si hay una versión nueva.
export SYFT_CHECK_FOR_APP_UPDATE=false

# La demo firma con una llave propia y sin registro de transparencia (Rekor),
# para que todo ocurra en tu máquina. Al verificar hay que decirlo de forma
# explícita: Cosign 3 exige por defecto una entrada en Rekor.
VERIFY_FLAGS=(--key "$OUT/cosign.pub" --rekor-threshold=0)

for herramienta in docker cosign syft python3; do
  if ! command -v "$herramienta" >/dev/null; then
    echo "Falta '$herramienta'. Cosign y Syft se instalan con ./instalar_herramientas.sh" >&2
    exit 1
  fi
done
