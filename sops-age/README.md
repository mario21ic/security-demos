# Secretos cifrados en Git con SOPS y age

Demo de cómo guardar contraseñas y tokens dentro del repositorio sin que
queden en claro. [SOPS](https://getsops.io) cifra solo los valores de un
archivo YAML, JSON o `.env`, y [age](https://age-encryption.org) aporta las
llaves: cada persona (y el CI) tiene un par, y el archivo se cifra para una
lista de llaves públicas.

```
  secretos.yaml ──▶ sops encrypt ──▶ secretos.enc.yaml ──▶ git push
                         │               claves legibles, valores ENC[...]
              llave de datos (AES-256)
                         │ cifrada una vez por destinatario
           ┌─────────────┼─────────────┐
        age de Ana   age de Beto   age del CI      ◀── lista en .sops.yaml
```

| Archivo | Rol |
| --- | --- |
| `run_demo.sh` | Crea un repositorio Git de prueba en una carpeta temporal y ejecuta los nueve pasos. |
| `secretos.ejemplo.yaml` | Configuración de ejemplo con valores inventados. Es lo que se cifra. |
| `app.ejemplo.env` | Lo mismo en formato `.env`, para el paso de variables de entorno. |
| `app.py` | App de juguete que recibe los secretos ya descifrados. Solo librería estándar. |

El archivo cifrado, `.sops.yaml` y las llaves no están en el repo: se generan
en cada ejecución, porque dependen de llaves privadas que nunca se suben.

## Cómo ejecutarla

Requisitos: `sops` 3.9 o superior (probada con 3.13.3), `age`, `git` y `python3`.

```bash
# macOS
brew install sops age

# Ubuntu / Debian
sudo apt install age
curl -LO https://github.com/getsops/sops/releases/download/v3.13.3/sops-v3.13.3.linux.amd64
sudo install sops-v3.13.3.linux.amd64 /usr/local/bin/sops
```

```bash
cd sops-age
./run_demo.sh
```

Tarda un par de segundos y no toca nada fuera de dos carpetas temporales: el
repositorio de prueba y las llaves privadas de los personajes. Al terminar
imprime sus rutas para seguir probando a mano. Con `DEMO_DIR=/ruta/vacia` se
elige dónde crear el repositorio.

## Qué muestra cada paso

| Paso | Qué se hace | Qué se ve |
| --- | --- | --- |
| 1 | `age-keygen` para Ana, Beto y el CI | Tres llaves públicas `age1...`. Las privadas quedan fuera del repo. |
| 2 | Se escribe `.sops.yaml` | La regla dice qué archivos se cifran, qué campos (`encrypted_regex`) y para quién (Ana y el CI). |
| 3 | `sops encrypt -i` | `host`, `usuario` y `url` siguen legibles; `password` y `token` pasan a `ENC[AES256_GCM,...]`. Se hace commit. |
| 4 | `sops decrypt` con cada llave | Ana y el CI leen los valores. Beto no está en la lista y recibe un error. |
| 5 | `sops exec-file` y `sops exec-env` | La app arranca con los secretos sin que existan en claro en el disco. |
| 6 | `sops set` y `git diff` | El diff solo toca el valor cambiado y el MAC. Con un filtro `textconv`, quien tiene llave ve el diff descifrado. |
| 7 | Se edita a mano el `host`, que no está cifrado | `sops decrypt` falla con `MAC mismatch`: el archivo completo está autenticado. |
| 8 | Se agrega a Beto en `.sops.yaml` y `sops updatekeys` | Beto ya puede descifrar. Los valores cifrados no cambian, solo la lista de destinatarios. |
| 9 | Se quita a Beto, `sops updatekeys` y `sops rotate` | La versión nueva no se abre con su llave, pero la del commit anterior sí. |

## Comandos sueltos

SOPS busca la llave privada en `~/.config/sops/age/keys.txt`, o en el archivo
que diga `SOPS_AGE_KEY_FILE`, o directamente en la variable `SOPS_AGE_KEY`
(útil en CI, cargada desde un secreto del pipeline).

```bash
# Generar tu llave y ver la parte pública
mkdir -p ~/.config/sops/age
age-keygen -o ~/.config/sops/age/keys.txt
age-keygen -y ~/.config/sops/age/keys.txt

# Cifrar en el sitio y descifrar a la salida estándar
sops encrypt -i secretos.enc.yaml
sops decrypt secretos.enc.yaml

# Un solo valor
sops decrypt --extract '["db"]["password"]' secretos.enc.yaml

# Editar: abre $EDITOR con el contenido en claro y cifra al guardar
sops edit secretos.enc.yaml

# Ejecutar un programa con los secretos
sops exec-env app.enc.env 'python3 app.py'
sops exec-file --output-type json secretos.enc.yaml 'python3 app.py {}'

# Después de cambiar la lista de llaves en .sops.yaml
sops updatekeys secretos.enc.yaml
sops rotate -i secretos.enc.yaml

# Diff descifrado en Git (cada persona lo configura en su copia)
echo '*.enc.yaml diff=sops' >> .gitattributes
git config diff.sops.textconv "sops decrypt"
```

## Ideas clave

- **Cifrado de sobre.** Los valores se cifran con una llave de datos AES-256 aleatoria, y esa llave se cifra una vez para cada destinatario. Dar acceso a alguien es cifrar de nuevo 32 bytes, no todo el archivo.
- **Las claves quedan en claro a propósito.** Se puede revisar un pull request y ver qué secreto cambió sin poder leerlo. El costo es que los nombres de los campos y la estructura son visibles para cualquiera con acceso al repo.
- **El MAC cubre también lo que no está cifrado.** Nadie puede cambiar el `host` o reordenar campos sin tener una llave, aunque pueda escribir en el repo.
- **Quitar una llave no revoca nada del pasado.** Git guarda las versiones anteriores, cifradas para la lista anterior. Cuando alguien sale del equipo hay que cambiar los secretos en su origen (la contraseña en la base de datos, el token en el proveedor). `sops rotate` solo protege lo que se escriba después.
- **La llave privada es ahora el secreto que hay que cuidar.** SOPS no elimina el problema, lo reduce a un archivo por persona. En equipos, el destinatario del CI suele ser una llave de KMS (AWS, GCP, Azure) o de Vault en vez de un archivo age, y SOPS admite mezclarlos en la misma lista.
- **SOPS no evita que alguien suba el archivo en claro por error.** Una convención de nombres (`*.enc.yaml`) ayuda, y un escáner de secretos en pre-commit como Gitleaks cubre el descuido.

## Limpieza

La demo solo deja las dos carpetas temporales cuyas rutas imprime al final
(`sops-age-demo.*` y `sops-age-llaves.*` dentro de `$TMPDIR` o `/tmp`).
Se pueden borrar sin más.
