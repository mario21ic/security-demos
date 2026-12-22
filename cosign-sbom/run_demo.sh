#!/usr/bin/env bash
# Recorre el ciclo completo: construir, firmar, verificar, generar el SBOM,
# atestarlo y comprobar que una imagen manipulada no pasa la verificación.
set -euo pipefail
cd "$(dirname "$0")"
source ./comun.sh

paso() { printf '\n\033[1m== %s ==\033[0m\n' "$*"; }

# Construye la imagen con la versión indicada, la sube al tag 1.0.0 y deja
# en la variable DIGEST el digest que devolvió el registry.
construir_y_subir() {
  # --provenance=false: una sola imagen en el registry, sin el índice con la
  # atestación de procedencia que añade BuildKit. Así los digests son más fáciles de seguir.
  docker build --quiet --provenance=false --build-arg "APP_VERSION=$1" -t "$REPO:1.0.0" app >/dev/null
  DIGEST="$(docker push "$REPO:1.0.0" | grep -o 'sha256:[0-9a-f]\{64\}' | tail -n 1)"
}

# Ejecuta un comando que TIENE que fallar y muestra el final de su error.
debe_fallar() {
  local salida
  if salida="$("$@" 2>&1)"; then
    echo "ERROR: se esperaba un fallo y el comando terminó bien: $*" >&2
    exit 1
  fi
  echo "$salida" | grep -i '^error' | head -n 1 | cut -c1-160
  echo "  -> rechazado, como se esperaba"
}

mkdir -p "$OUT"

paso "0. Registry local en $REGISTRY"
# Se parte de un registry vacío para que cada ejecución dé el mismo resultado.
docker compose down -v 2>/dev/null
docker compose up -d registry 2>/dev/null
for _ in $(seq 1 30); do
  curl -fsS "http://$REGISTRY/v2/" >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS "http://$REGISTRY/v2/" >/dev/null

paso "1. Construir y subir la imagen"
construir_y_subir 1.0.0
BUENA="$REPO@$DIGEST"
echo "Tag:    $REPO:1.0.0"
echo "Digest: $DIGEST"

paso "2. Generar el par de llaves de Cosign"
if [ ! -f "$OUT/cosign.key" ]; then
  cosign generate-key-pair --output-key-prefix "$OUT/cosign"
else
  echo "Se reutiliza $OUT/cosign.key"
fi
# Configuración de firma sin servicios externos: ni Fulcio, ni Rekor, ni sello de tiempo.
cosign signing-config create --out "$OUT/signing-config.json"
SIGN_FLAGS=(--key "$OUT/cosign.key" --signing-config "$OUT/signing-config.json")

paso "3. Firmar la imagen (por digest, nunca por tag)"
cosign sign "${SIGN_FLAGS[@]}" -a equipo=plataforma -a commit=abc1234 "$BUENA"

paso "4. Verificar la firma con la llave pública"
cosign verify "${VERIFY_FLAGS[@]}" "$BUENA" 2>/dev/null | python3 -m json.tool

paso "5. Generar el SBOM con Syft"
syft scan "registry:$BUENA" --quiet \
  -o "cyclonedx-json=$OUT/sbom.cdx.json" \
  -o "spdx-json=$OUT/sbom.spdx.json"
python3 - "$OUT/sbom.cdx.json" <<'PY'
import collections
import json
import sys

# Syft también lista archivos sueltos; aquí solo interesan los paquetes.
componentes = [c for c in json.load(open(sys.argv[1]))["components"] if c["type"] != "file"]
por_tipo = collections.Counter(c.get("purl", "sin purl").split("/")[0] for c in componentes)
print(f"{len(componentes)} paquetes en la imagen:")
for tipo, cantidad in por_tipo.most_common():
    print(f"  {cantidad:4d}  {tipo}")
PY

paso "6. Atestar el SBOM: firmarlo y unirlo al digest de la imagen"
cosign attest "${SIGN_FLAGS[@]}" --type cyclonedx --predicate "$OUT/sbom.cdx.json" "$BUENA"

paso "7. Lo que ahora cuelga de la imagen en el registry"
cosign tree "$BUENA"

paso "8. Verificar la atestación y consultar el SBOM firmado"
cosign verify-attestation "${VERIFY_FLAGS[@]}" --type cyclonedx "$BUENA" 2>/dev/null >"$OUT/atestacion.json"
echo "¿Esta imagen lleva Flask, Werkzeug u OpenSSL? ¿Qué versión?"
python3 - "$OUT/atestacion.json" <<'PY'
import base64
import json
import sys

# verify-attestation devuelve un sobre DSSE por línea; el SBOM va en payload -> predicate.
sobre = json.loads(open(sys.argv[1]).readline())
declaracion = json.loads(base64.b64decode(sobre["payload"]))
print("  sujeto:", declaracion["subject"][0]["digest"]["sha256"][:16] + "…")
buscados = {"flask", "werkzeug", "openssl", "libssl3"}
for c in declaracion["predicate"]["components"]:
    if c["name"].lower() in buscados:
        print(f"  {c['name']:10s} {c['version']:14s} {c.get('purl', '')}")
PY

paso "9. Ataque: alguien sube otra imagen con el mismo tag"
construir_y_subir 1.0.0-troyano
MALA="$REPO@$DIGEST"
echo "El tag $REPO:1.0.0 ahora apunta a $DIGEST"
echo "Verificar el tag:"
debe_fallar cosign verify "${VERIFY_FLAGS[@]}" "$REPO:1.0.0"

paso "10. Ataque: el atacante firma su imagen con su propia llave"
if [ ! -f "$OUT/atacante.key" ]; then
  cosign generate-key-pair --output-key-prefix "$OUT/atacante" >/dev/null 2>&1
fi
cosign sign --key "$OUT/atacante.key" --signing-config "$OUT/signing-config.json" "$MALA" 2>/dev/null
echo "La imagen manipulada ya tiene una firma, pero no es de nuestra llave:"
debe_fallar cosign verify "${VERIFY_FLAGS[@]}" "$REPO:1.0.0"

paso "11. Control de admisión: desplegar solo lo verificado"
./desplegar.sh "$REPO:1.0.0" || echo "  -> el despliegue del tag manipulado se detuvo"
echo
./desplegar.sh "$BUENA"

echo
echo "Archivos generados en out/. El registry sigue levantado; para apagarlo: docker compose down -v"
