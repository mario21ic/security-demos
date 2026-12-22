#!/usr/bin/env bash
# Construye una imagen vulnerable y otra corregida, y las escanea con Trivy.
#
# Variables opcionales:
#   TRIVY_IMAGE        imagen de Trivy a usar si no hay binario local
#   TRIVY_DOCKER_OPTS  opciones extra para "docker run" (por ejemplo, un proxy)
#   BUILD_OPTS         opciones extra para "docker build"
set -uo pipefail
cd "$(dirname "$0")"

# Trivy fijado por versión Y por digest: el tag puede moverse, el digest no.
# (En marzo de 2026 un atacante publicó Trivy 0.69.4 con malware y movió los
# tags de trivy-action; quien fijaba por digest no se vio afectado.)
TRIVY_IMAGE="${TRIVY_IMAGE:-aquasec/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36}"
VULNERABLE="trivy-demo:vulnerable"
CORREGIDA="trivy-demo:fixed"

command -v docker >/dev/null || { echo "Falta docker." >&2; exit 1; }

if command -v trivy >/dev/null; then
  trivy_cmd() { trivy "$@"; }
  echo "Usando el Trivy instalado: $(trivy --version | head -n 1)"
else
  # shellcheck disable=SC2086
  trivy_cmd() {
    docker run --rm \
      -v /var/run/docker.sock:/var/run/docker.sock \
      -v trivy-demo-cache:/root/.cache/trivy \
      -v "$PWD":/work -w /work \
      ${TRIVY_DOCKER_OPTS:-} "$TRIVY_IMAGE" "$@"
  }
  echo "Usando Trivy desde Docker: $TRIVY_IMAGE"
fi

titulo() { printf '\n\033[1m=== %s ===\033[0m\n' "$*"; }

mkdir -p reportes

titulo "0. Preparación: llave de mentira y construcción de las dos imágenes"
if [ ! -f app/deploy_key.pem ]; then
  openssl genrsa -out app/deploy_key.pem 2048 2>/dev/null \
    || { echo "Falta openssl para generar la llave de mentira." >&2; exit 1; }
  echo "Generada app/deploy_key.pem (llave falsa, ignorada por git)."
fi
# shellcheck disable=SC2086
docker build -q ${BUILD_OPTS:-} -f Dockerfile.vulnerable -t "$VULNERABLE" . || exit 1
# shellcheck disable=SC2086
docker build -q ${BUILD_OPTS:-} -f Dockerfile.fixed -t "$CORREGIDA" . || exit 1

titulo "1. Imagen vulnerable: CVE altos y críticos, y secretos (resumen)"
trivy_cmd image --scanners vuln,secret --severity HIGH,CRITICAL \
  --table-mode summary --quiet "$VULNERABLE"
echo "(Para ver cada CVE: trivy image --severity HIGH,CRITICAL $VULNERABLE)"

titulo "2. Imagen corregida: mismo escaneo"
trivy_cmd image --scanners vuln,secret --severity HIGH,CRITICAL \
  --quiet "$CORREGIDA"

titulo "3. Comparación (todas las severidades)"
trivy_cmd image --scanners vuln,secret --format json \
  --output reportes/vulnerable.json --quiet "$VULNERABLE"
trivy_cmd image --scanners vuln,secret --format json \
  --output reportes/fixed.json --quiet "$CORREGIDA"
python3 resumen.py reportes/vulnerable.json reportes/fixed.json

titulo "4. Malas prácticas en los Dockerfile (trivy config)"
echo "--- Dockerfile.vulnerable"
trivy_cmd config --quiet Dockerfile.vulnerable
echo "--- Dockerfile.fixed"
trivy_cmd config --quiet Dockerfile.fixed

# Puerta de calidad: falla si hay algo alto o crítico que YA tiene arreglo.
# Uso: puerta <imagen> <reporte.json> [opciones extra de trivy]
puerta() {
  local imagen="$1" reporte="$2"
  shift 2
  trivy_cmd image --scanners vuln,secret --severity HIGH,CRITICAL \
    --ignore-unfixed --exit-code 1 --quiet \
    --format json --output "$reporte" "$@" "$imagen"
  local codigo=$?
  if [ "$codigo" -eq 0 ]; then
    echo "  $imagen -> código $codigo: PASA, se puede publicar"
  else
    echo "  $imagen -> código $codigo: BLOQUEADA, el pipeline falla"
    python3 resumen.py --bloqueos "$reporte"
  fi
}

titulo "5. Puerta de calidad para CI (--exit-code 1)"
puerta "$VULNERABLE" reportes/puerta-vulnerable.json
puerta "$CORREGIDA" reportes/puerta-fixed.json

titulo "6. La misma puerta, con una excepción documentada (.trivyignore.yaml)"
puerta "$VULNERABLE" reportes/puerta-vulnerable-excepciones.json --ignorefile .trivyignore.yaml
puerta "$CORREGIDA" reportes/puerta-fixed-excepciones.json --ignorefile .trivyignore.yaml

echo
echo "Reportes JSON en $(pwd)/reportes/"
