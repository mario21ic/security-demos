#!/usr/bin/env bash
# Demo de Gitleaks como hook pre-commit.
#
# Crea un repo de pruebas en una carpeta temporal (no toca este repo), le
# instala el hook e intenta varios commits para ver cuáles pasan y cuáles no.
#
# Los "secretos" se generan al azar en cada ejecución y solo existen en esa
# carpeta temporal. No abren nada, y no hay ninguno escrito en este repo.
set -uo pipefail
DEMO="$(cd "$(dirname "$0")" && pwd)"

# Gitleaks: el del sistema o, si no hay, el que deja instalar_gitleaks.sh.
PATH="$DEMO/.bin:$PATH"
export PATH
command -v git >/dev/null || { echo "Falta git." >&2; exit 1; }
command -v gitleaks >/dev/null || {
  echo "Falta gitleaks. Instálalo o ejecuta ./instalar_gitleaks.sh" >&2
  exit 1
}

titulo() { printf '\n\033[1m=== %s ===\033[0m\n' "$*"; }
nota() { printf '\033[2m# %s\033[0m\n' "$*"; }
aleatorio() { LC_ALL=C tr -dc "$1" </dev/urandom 2>/dev/null | head -c "$2"; }

# Intenta un commit y dice si el resultado es el que la demo espera.
commit() {
  local esperado="$1" mensaje="$2"
  shift 2
  echo "\$ git commit $* -m \"$mensaje\""
  if git commit -q "$@" -m "$mensaje"; then
    printf '\033[32m>> Commit ACEPTADO\033[0m'
    [ "$esperado" = pasa ] && echo || { echo " (se esperaba un bloqueo)"; exit 1; }
  else
    printf '\033[31m>> Commit BLOQUEADO por el hook\033[0m'
    [ "$esperado" = bloquea ] && echo || { echo " (se esperaba que pasara)"; exit 1; }
  fi
}

# Credenciales de mentira con el formato de las reales. El prefijo es lo que
# reconocen las reglas de Gitleaks; el resto es aleatorio.
AWS_FALSA="AKIA$(aleatorio 'A-Z2-7' 16)"
GITHUB_FALSO="ghp_$(aleatorio 'a-zA-Z0-9' 36)"
ACME_FALSO="acme_live_$(aleatorio 'a-f0-9' 32)"
FIXTURE_FALSO="ghp_$(aleatorio 'a-zA-Z0-9' 36)"

titulo "0. Preparación: repo de pruebas con el hook instalado"
REPO="$(mktemp -d "${TMPDIR:-/tmp}/gitleaks-demo.XXXXXX")"
cd "$REPO" || exit 1
git init -q -b main
git config user.name "Demo Gitleaks"
git config user.email "demo@example.com"
git config commit.gpgsign false
cp "$DEMO/.gitleaks.toml" .gitleaks.toml
cp "$DEMO/hooks/pre-commit" .git/hooks/pre-commit
chmod +x .git/hooks/pre-commit
echo "Repo de pruebas: $REPO"
echo "Gitleaks $(gitleaks version) en $(command -v gitleaks)"
echo "Hook: .git/hooks/pre-commit    Reglas: .gitleaks.toml"

titulo "1. Un commit sin secretos pasa"
cat > app.py <<'PY'
import os

# Bien hecho: la credencial llega por el entorno, no vive en el código.
API_TOKEN = os.environ["API_TOKEN"]
PY
git add .
commit pasa "app inicial"

titulo "2. Un commit con credenciales queda bloqueado"
cat > config.py <<PY
# "Solo para probar rápido, luego lo quito"
AWS_ACCESS_KEY_ID = "$AWS_FALSA"
GITHUB_TOKEN = "$GITHUB_FALSO"
PY
git add config.py
commit bloquea "configuración de despliegue"
nota "Gitleaks dice la regla, el archivo y la línea. El secreto sale tapado por --redact."
nota "El commit no existe: git log sigue teniendo uno solo."
git log --oneline
git restore --staged config.py
mv config.py config.py.sin-commit

titulo "3. Una regla propia detecta el token interno de la empresa"
cat > pagos.py <<PY
PASARELA = "$ACME_FALSO"
PY
git add pagos.py
commit bloquea "integración de pagos"
nota "Ninguna regla pública conoce ese formato. Lo detecta la regla acme-token-interno de .gitleaks.toml."
git restore --staged pagos.py
mv pagos.py pagos.py.sin-commit

titulo "4. Falsos positivos: dos formas de aceptarlos sin apagar el hook"
mkdir -p tests/fixtures
cat > tests/test_cliente.py <<PY
# Token inventado para una prueba unitaria.
TOKEN_DE_PRUEBA = "$FIXTURE_FALSO"  # gitleaks:allow
PY
cat > tests/fixtures/respuesta.json <<JSON
{"token": "$FIXTURE_FALSO"}
JSON
git add tests
commit pasa "pruebas del cliente"
nota "tests/test_cliente.py pasa por el comentario gitleaks:allow en esa línea."
nota "tests/fixtures/ pasa por la excepción de ruta ([[allowlists]]) en .gitleaks.toml."

titulo "5. El hook se puede saltar: --no-verify"
mv config.py.sin-commit config.py
git add config.py
commit pasa "configuración de despliegue (con prisa)" --no-verify
nota "El hook vive en la máquina de cada persona y es voluntario."
nota "Por eso el mismo escaneo se repite en CI (github-actions-ejemplo.yml)."

titulo "6. Lo que haría CI: escanear el historial completo"
echo "\$ gitleaks git --redact --no-banner --verbose"
gitleaks git --redact --no-banner --verbose
echo ">> Código de salida: $? (distinto de 0 hace fallar el job)"

titulo "7. Borrar el archivo en otro commit no borra el secreto"
git rm -q config.py
commit pasa "quito las credenciales"
nota "El hook deja pasar este commit porque no añade ningún secreto. Pero el historial lo conserva:"
echo "\$ gitleaks git --redact --no-banner"
gitleaks git --redact --no-banner
echo ">> Código de salida: $?"
nota "Una credencial que llegó a un commit hay que darla por filtrada y rotarla."

titulo "8. Baseline: adoptar Gitleaks en un repo que ya tiene hallazgos"
BASELINE="$REPO.baseline.json"
echo "\$ gitleaks git --redact --report-path baseline.json"
gitleaks git --redact --no-banner --log-level error --report-path "$BASELINE"
echo "\$ gitleaks git --redact --baseline-path baseline.json"
gitleaks git --redact --no-banner --baseline-path "$BASELINE"
echo ">> Código de salida: $?"
nota "Lo ya conocido (y ya rotado) queda anotado en el baseline; solo bloquea lo nuevo."
nota "Generado con --redact, el baseline no contiene los secretos y se puede versionar."

titulo "9. Lo mismo con el framework pre-commit"
if command -v pre-commit >/dev/null; then
  cp "$DEMO/pre-commit-config-ejemplo.yaml" .pre-commit-config.yaml
  git add .pre-commit-config.yaml
  # -f reemplaza el hook manual de los pasos anteriores.
  pre-commit install -f
  mv pagos.py.sin-commit pagos.py
  git add pagos.py
  commit bloquea "integración de pagos"
  nota "Ahora el hook lo gestiona pre-commit y su configuración va versionada en el repo."
else
  echo "pre-commit no está instalado; paso omitido. (pip install pre-commit)"
fi

titulo "Fin"
echo "El repo de pruebas queda en $REPO por si quieres explorarlo."
echo "Para borrarlo todo: rm -rf ${TMPDIR:-/tmp}/gitleaks-demo.*"
