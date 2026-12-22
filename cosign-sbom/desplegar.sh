#!/usr/bin/env bash
# "Despliegue" con control de admisión: solo ejecuta la imagen si
#   1. tiene una firma válida hecha con nuestra llave, y
#   2. tiene un SBOM (CycloneDX) atestado con esa misma llave.
# Uso: ./desplegar.sh localhost:5050/tienda:1.0.0
set -euo pipefail
source "$(dirname "$0")/comun.sh"

imagen="${1:?Uso: $0 <imagen>}"

echo "Verificando la firma de $imagen"
if ! firmas="$(cosign verify "${VERIFY_FLAGS[@]}" "$imagen" 2>/dev/null)"; then
  echo "RECHAZADA: no tiene una firma válida de nuestra llave." >&2
  exit 1
fi

# La firma dice qué digest se firmó. A partir de aquí se usa ese digest y no
# el tag, para ejecutar exactamente lo que se verificó.
digest="$(python3 -c 'import json, sys; print(json.load(sys.stdin)[0]["critical"]["image"]["docker-manifest-digest"])' <<<"$firmas")"
nombre="${imagen%%@*}"
ultimo="${nombre##*/}"
fijada="${nombre%/*}/${ultimo%%:*}@$digest"

echo "Verificando la atestación del SBOM de $fijada"
if ! cosign verify-attestation "${VERIFY_FLAGS[@]}" --type cyclonedx "$fijada" >/dev/null 2>&1; then
  echo "RECHAZADA: no tiene un SBOM atestado con nuestra llave." >&2
  exit 1
fi

echo "ACEPTADA: se ejecuta $fijada"
docker run --rm --quiet "$fijada" python -c 'import os; print("  tienda versión", os.environ["APP_VERSION"], "en marcha")'
