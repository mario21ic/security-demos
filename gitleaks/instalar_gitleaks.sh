#!/usr/bin/env bash
# Descarga Gitleaks a .bin/ dentro de esta carpeta, sin tocar el sistema.
# La versión está fijada y el archivo se comprueba contra su SHA-256 antes de
# usarlo: una herramienta de seguridad también es parte de la cadena de
# suministro.
set -euo pipefail
cd "$(dirname "$0")"

VERSION="8.30.1"

case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)   PLATAFORMA="linux_x64";    SHA="551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb" ;;
  Linux-aarch64)  PLATAFORMA="linux_arm64";  SHA="e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080" ;;
  Darwin-x86_64)  PLATAFORMA="darwin_x64";   SHA="dfe101a4db2255fc85120ac7f3d25e4342c3c20cf749f2c20a18081af1952709" ;;
  Darwin-arm64)   PLATAFORMA="darwin_arm64"; SHA="b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5" ;;
  *) echo "Plataforma no contemplada: $(uname -s) $(uname -m). Instala Gitleaks a mano." >&2; exit 1 ;;
esac

ARCHIVO="gitleaks_${VERSION}_${PLATAFORMA}.tar.gz"
URL="https://github.com/gitleaks/gitleaks/releases/download/v${VERSION}/${ARCHIVO}"

mkdir -p .bin
echo "Descargando ${URL}"
curl -fsSL -o ".bin/${ARCHIVO}" "$URL"

if command -v sha256sum >/dev/null; then
  echo "${SHA}  .bin/${ARCHIVO}" | sha256sum -c -
else
  echo "${SHA}  .bin/${ARCHIVO}" | shasum -a 256 -c -
fi

tar -xzf ".bin/${ARCHIVO}" -C .bin gitleaks
echo "Instalado: .bin/gitleaks $(.bin/gitleaks version)"
