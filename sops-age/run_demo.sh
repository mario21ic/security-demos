#!/usr/bin/env bash
# Secretos cifrados en Git con SOPS y age, de punta a punta.
#
# Crea un repositorio Git de prueba en una carpeta temporal, con tres
# personajes (Ana, Beto y el CI), cada uno con su llave age, y recorre el
# ciclo de vida de un archivo de secretos: cifrar, usar, editar, detectar
# manipulación, dar acceso y quitarlo.
#
# Variables opcionales:
#   DEMO_DIR  carpeta donde crear el repositorio de prueba (debe estar vacía)
set -uo pipefail
ORIGEN="$(cd "$(dirname "$0")" && pwd)"

for herramienta in sops age-keygen git python3; do
  command -v "$herramienta" >/dev/null \
    || { echo "Falta $herramienta. Mira la sección de requisitos del README." >&2; exit 1; }
done

titulo() { printf '\n\033[1m=== %s ===\033[0m\n' "$*"; }
nota()   { printf '\033[2m# %s\033[0m\n' "$*"; }
# Muestra el comando y lo ejecuta.
correr() { printf '\033[36m$ %s\033[0m\n' "$*"; "$@"; }
# Para lo que DEBE fallar: ejecuta el comando con la llave de alguien,
# comprueba que falla y muestra el inicio del error.
debe_fallar() {
  local quien="$1"; shift
  printf '\033[36m[%s] $ %s\033[0m\n' "$quien" "$*"
  if SOPS_AGE_KEY_FILE="$LLAVES/$quien.txt" "$@" >/dev/null 2>"$LLAVES/error.txt"; then
    echo "ERROR: se esperaba un fallo y el comando funcionó." >&2
    exit 1
  fi
  grep -v '^$' "$LLAVES/error.txt" | head -n 2 | cut -c1-90 | sed 's/^/  /'
  echo "  (falló, como se esperaba)"
}
# Ejecuta un comando con la llave privada de uno de los personajes.
como() {
  local quien="$1"; shift
  printf '\033[36m[%s] $ %s\033[0m\n' "$quien" "$*"
  SOPS_AGE_KEY_FILE="$LLAVES/$quien.txt" "$@"
}
publica() { grep -o 'age1[a-z0-9]*' "$LLAVES/$1.txt" | head -n 1; }

# Escribe .sops.yaml con los destinatarios indicados (nombres de personajes).
escribir_sops_yaml() {
  {
    echo "# Reglas de SOPS: qué archivos se cifran, qué campos y para quién."
    echo "creation_rules:"
    echo "  - path_regex: '\\.enc\\.(yaml|env)\$'"
    echo "    # En YAML solo se cifran los valores de estas claves; el resto"
    echo "    # queda legible para que los diffs y las revisiones sirvan."
    echo "    encrypted_regex: '^(password|token|DB_PASSWORD|API_TOKEN)\$'"
    echo "    age: >-"
    local primero=1 quien
    for quien in "$@"; do
      if [ "$primero" = 1 ]; then primero=0; else echo ","; fi
      printf '      %s' "$(publica "$quien")"
    done
    echo
  } > .sops.yaml
}

REPO="${DEMO_DIR:-$(mktemp -d "${TMPDIR:-/tmp}/sops-age-demo.XXXXXX")}"
mkdir -p "$REPO"
if [ -n "$(ls -A "$REPO")" ]; then
  echo "La carpeta $REPO no está vacía. Usa otra en DEMO_DIR." >&2
  exit 1
fi
# Las llaves privadas viven FUERA del repositorio, como en la vida real
# (por defecto SOPS las busca en ~/.config/sops/age/keys.txt).
LLAVES="$(mktemp -d "${TMPDIR:-/tmp}/sops-age-llaves.XXXXXX")"
chmod 700 "$LLAVES"

# La demo no debe usar llaves reales que ya existan en esta máquina.
unset SOPS_AGE_KEY SOPS_AGE_KEY_CMD SOPS_AGE_RECIPIENTS SOPS_AGE_SSH_PRIVATE_KEY_FILE
export SOPS_AGE_KEY_FILE="$LLAVES/nadie.txt"

cd "$REPO" || exit 1
git init -q -b main .
git config user.name "Demo SOPS"
git config user.email "demo@example.com"
git config commit.gpgsign false

titulo "1. Cada persona genera su par de llaves age"
for quien in ana beto ci; do
  age-keygen -o "$LLAVES/$quien.txt" 2>/dev/null
  printf '  %-5s llave pública: %s\n' "$quien" "$(publica "$quien")"
done
nota "La llave pública se comparte. La privada (AGE-SECRET-KEY-1...) no sale de"
nota "la máquina de su dueño: aquí están en $LLAVES"

titulo "2. .sops.yaml: quién puede descifrar y qué campos se cifran"
escribir_sops_yaml ana ci
correr cat .sops.yaml
nota "Destinatarios iniciales: Ana y el CI. Beto todavía no."

titulo "3. Cifrar el archivo de secretos"
correr cat "$ORIGEN/secretos.ejemplo.yaml"
echo
cp "$ORIGEN/secretos.ejemplo.yaml" secretos.enc.yaml
correr sops encrypt -i secretos.enc.yaml || exit 1
correr cat secretos.enc.yaml
nota "Las claves y los valores no sensibles siguen legibles; password y token"
nota "son ENC[AES256_GCM,...]. El bloque sops guarda la llave de datos cifrada"
nota "una vez por destinatario y un MAC de todo el contenido."
if grep -q 'de-mentira' secretos.enc.yaml; then
  echo "ERROR: quedó un secreto en claro." >&2; exit 1
fi
git add .sops.yaml secretos.enc.yaml
git commit -q -m "Secretos cifrados con SOPS y age"
echo "  Commit hecho: en Git solo hay texto cifrado."

titulo "4. Descifrar: solo quien tiene una llave privada de la lista"
como ana sops decrypt --extract '["db"]["password"]' secretos.enc.yaml; echo
como ci sops decrypt --extract '["api"]["token"]' secretos.enc.yaml; echo
debe_fallar beto sops decrypt secretos.enc.yaml

titulo "5. Usar los secretos sin escribirlos en claro en el disco"
cp "$ORIGEN/app.py" app.py
nota "exec-file descifra a una tubería (FIFO) y pasa su ruta a la app:"
como ci sops exec-file --output-type json secretos.enc.yaml 'python3 app.py {}'
echo
nota "exec-env hace lo mismo con variables de entorno, desde un .env cifrado:"
cp "$ORIGEN/app.ejemplo.env" app.enc.env
correr sops encrypt -i app.enc.env || exit 1
correr cat app.enc.env
como ci sops exec-env app.enc.env 'python3 app.py'
git add app.py app.enc.env
git commit -q -m "App y variables de entorno cifradas"

titulo "6. Editar un secreto: el diff de Git sigue siendo útil"
nota "En el día a día se usa 'sops edit secretos.enc.yaml', que abre el editor"
nota "con el contenido en claro y vuelve a cifrar al guardar. Sin editor:"
como ana sops set secretos.enc.yaml '["db"]["password"]' '"clave-NUEVA-de-mentira"'
nota "Diff normal: solo cambian ese valor y el MAC (y la fecha de modificación)."
git --no-pager diff --stat
git --no-pager diff -U0 | grep '^[+-] ' | cut -c1-100
echo
nota "Con un filtro textconv, quien tiene llave ve el diff en claro:"
printf '*.enc.yaml diff=sops\n' > .gitattributes
git config diff.sops.textconv "sops decrypt"
SOPS_AGE_KEY_FILE="$LLAVES/ana.txt" git --no-pager diff -U0 -- secretos.enc.yaml | grep '^[+-] '
git add .gitattributes secretos.enc.yaml
git commit -q -m "Cambia la contraseña de la base de datos"

titulo "7. Manipulación: cambiar un valor que no está cifrado"
nota "Un atacante con acceso de escritura al repo apunta la app a su servidor."
nota "El host no está cifrado, pero el MAC cubre todo el archivo:"
python3 - <<'PY'
import pathlib
ruta = pathlib.Path("secretos.enc.yaml")
ruta.write_text(ruta.read_text().replace("db.interna.example", "db.atacante.example"))
PY
git --no-pager diff --no-textconv -U0 | grep '^[+-] '
debe_fallar ana sops decrypt secretos.enc.yaml
git checkout -q -- secretos.enc.yaml

titulo "8. Dar acceso a Beto"
escribir_sops_yaml ana beto ci
nota "Se agrega su llave pública a .sops.yaml y alguien que ya tiene acceso"
nota "vuelve a cifrar la llave de datos para la nueva lista:"
for archivo in secretos.enc.yaml app.enc.env; do
  printf '\033[36m[ana] $ sops updatekeys -y %s\033[0m\n' "$archivo"
  SOPS_AGE_KEY_FILE="$LLAVES/ana.txt" sops updatekeys -y "$archivo" 2>&1 \
    | grep -E '^(\+\+\+|---|    age1)'
done
como beto sops decrypt --extract '["db"]["password"]' secretos.enc.yaml; echo
git add -A
git commit -q -m "Da acceso a Beto"
nota "Los valores cifrados no cambiaron: solo se agregó una entrada en sops.age."

titulo "9. Beto deja el equipo: quitar la llave NO basta"
escribir_sops_yaml ana ci
for archivo in secretos.enc.yaml app.enc.env; do
  como ana sops updatekeys -y "$archivo" >/dev/null 2>&1
  # rotate genera una llave de datos nueva y vuelve a cifrar todos los valores.
  como ana sops rotate -i "$archivo"
done
git add -A
git commit -q -m "Quita el acceso de Beto y rota la llave de datos"
nota "La versión actual ya no se abre con la llave de Beto:"
debe_fallar beto sops decrypt secretos.enc.yaml
nota "Pero el historial de Git no se borra. El commit anterior sigue cifrado"
nota "para él, y lo puede leer con una copia vieja del repo:"
git show HEAD~1:secretos.enc.yaml > "$LLAVES/version-anterior.enc.yaml"
como beto sops decrypt --extract '["db"]["password"]' "$LLAVES/version-anterior.enc.yaml"; echo
nota "Por eso, al quitar a alguien hay que cambiar los secretos de verdad"
nota "(contraseña de la base, token de la API) y no solo volver a cifrarlos."

titulo "Listo"
git --no-pager log --oneline
echo
echo "Repositorio de prueba: $REPO"
echo "Llaves privadas:       $LLAVES"
echo "Para seguir probando como Ana:"
echo "  cd $REPO && export SOPS_AGE_KEY_FILE=$LLAVES/ana.txt"
echo "  sops edit secretos.enc.yaml"
