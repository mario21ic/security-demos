#!/usr/bin/env bash
# Descarga Cosign y Syft en ./bin y comprueba su SHA-256 contra el archivo
# de checksums que publica cada release. Solo Linux y macOS, amd64 o arm64.
set -euo pipefail
cd "$(dirname "$0")"

COSIGN_VERSION="${COSIGN_VERSION:-v3.1.7}"
SYFT_VERSION="${SYFT_VERSION:-v1.58.0}"

os="$(uname -s | tr '[:upper:]' '[:lower:]')"
case "$(uname -m)" in
  x86_64 | amd64) arch=amd64 ;;
  arm64 | aarch64) arch=arm64 ;;
  *) echo "Arquitectura no soportada: $(uname -m)" >&2; exit 1 ;;
esac

sha256() {
  if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1
}

# comprobar <archivo> <nombre en el archivo de checksums> <archivo de checksums>
comprobar() {
  local esperado obtenido
  esperado="$(awk -v n="$2" '$2 == n || $2 == "*" n {print $1}' "$3")"
  obtenido="$(sha256 "$1")"
  if [ -z "$esperado" ] || [ "$esperado" != "$obtenido" ]; then
    echo "El SHA-256 de $2 no coincide (esperado: ${esperado:-ninguno}, obtenido: $obtenido)" >&2
    exit 1
  fi
  echo "  SHA-256 correcto: $2"
}

mkdir -p bin
tmp="$(mktemp -d)"

echo "Cosign $COSIGN_VERSION"
base="https://github.com/sigstore/cosign/releases/download/$COSIGN_VERSION"
curl -fsSL -o "$tmp/cosign-$os-$arch" "$base/cosign-$os-$arch"
curl -fsSL -o "$tmp/cosign_checksums.txt" "$base/cosign_checksums.txt"
comprobar "$tmp/cosign-$os-$arch" "cosign-$os-$arch" "$tmp/cosign_checksums.txt"
install -m 0755 "$tmp/cosign-$os-$arch" bin/cosign

echo "Syft $SYFT_VERSION"
v="${SYFT_VERSION#v}"
base="https://github.com/anchore/syft/releases/download/$SYFT_VERSION"
curl -fsSL -o "$tmp/syft_${v}_${os}_${arch}.tar.gz" "$base/syft_${v}_${os}_${arch}.tar.gz"
curl -fsSL -o "$tmp/syft_checksums.txt" "$base/syft_${v}_checksums.txt"
comprobar "$tmp/syft_${v}_${os}_${arch}.tar.gz" "syft_${v}_${os}_${arch}.tar.gz" "$tmp/syft_checksums.txt"
tar -xzf "$tmp/syft_${v}_${os}_${arch}.tar.gz" -C "$tmp" syft
install -m 0755 "$tmp/syft" bin/syft

echo
echo "Instalado en $(pwd)/bin:"
bin/cosign version 2>&1 | grep GitVersion
bin/syft version | grep '^Version'
