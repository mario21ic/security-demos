# Detección de secretos con Gitleaks en pre-commit

Demo de cómo [Gitleaks](https://github.com/gitleaks/gitleaks) evita que una
credencial llegue a un commit. Un hook `pre-commit` revisa lo que está en el
index y, si encuentra algo con forma de secreto, el commit no se crea.

```
  git add ──▶ git commit ──▶ hook pre-commit ──▶ gitleaks git --pre-commit --staged
                                                      │
                                    sin hallazgos ────┼──── con hallazgos
                                          ▼                      ▼
                                   se crea el commit      commit bloqueado

  git commit --no-verify salta el hook ──▶ por eso el mismo escaneo se repite en CI
```

| Archivo | Rol |
| --- | --- |
| `run_demo.sh` | Crea un repo de pruebas en una carpeta temporal y ejecuta los nueve pasos. |
| `hooks/pre-commit` | El hook, en seis líneas de shell. Se copia a `.git/hooks/`. |
| `.gitleaks.toml` | Reglas por defecto, una regla propia y una excepción por ruta. |
| `pre-commit-config-ejemplo.yaml` | El mismo hook gestionado con el framework [pre-commit](https://pre-commit.com). |
| `github-actions-ejemplo.yml` | El escaneo del historial como workflow de GitHub Actions. |
| `instalar_gitleaks.sh` | Descarga Gitleaks 8.30.1 a `.bin/` y comprueba su SHA-256. |

## Cómo ejecutarla

Requisitos: `git` y Gitleaks 8.19 o superior. Si no lo tienes instalado,
`instalar_gitleaks.sh` lo deja en `.bin/`, dentro de esta carpeta.

```bash
cd gitleaks
./instalar_gitleaks.sh   # solo si no tienes gitleaks en el PATH
./run_demo.sh
```

Tarda unos segundos. El paso 9 es opcional y solo se ejecuta si tienes
`pre-commit` instalado (`pip install pre-commit`).

La demo no toca este repo: trabaja en `/tmp/gitleaks-demo.XXXXXX`. Las
credenciales que usa son de mentira, se generan al azar en cada ejecución y
solo existen en esa carpeta. En este repo no hay ninguna escrita, a propósito:
un secreto subido a Git es justo lo que la demo enseña a evitar.

## Qué muestra cada paso

| Paso | Qué se hace | Resultado |
| --- | --- | --- |
| 1 | Commit de un `app.py` que lee el token del entorno | Pasa. |
| 2 | Commit de un `config.py` con una llave de AWS y un token de GitHub | Bloqueado por las reglas `aws-access-token` y `github-pat`. |
| 3 | Commit de un token interno con formato `acme_live_...` | Bloqueado por la regla propia `acme-token-interno`. |
| 4 | Commit de datos de prueba que parecen tokens | Pasa: una línea lleva `# gitleaks:allow` y la otra está en `tests/fixtures/`. |
| 5 | El commit del paso 2 con `git commit --no-verify` | Pasa. El hook no se ejecuta. |
| 6 | `gitleaks git` sobre todo el historial, como haría CI | Encuentra los dos secretos y dice en qué commit entraron. |
| 7 | Se borra `config.py` en un commit nuevo | El hook lo deja pasar, pero el escaneo del historial los sigue encontrando. |
| 8 | Se genera un baseline y se vuelve a escanear con él | Cero hallazgos: lo ya conocido no bloquea, lo nuevo sí. |
| 9 | El hook se reinstala con el framework pre-commit | Bloquea igual que el hook manual. |

Así se ve un commit bloqueado (paso 2):

```
$ git commit -m "configuración de despliegue"
Finding:     GITHUB_TOKEN = "REDACTED
Secret:      REDACTED
RuleID:      github-pat
Entropy:     4.634184
File:        config.py
Line:        3
Fingerprint: config.py:github-pat:3

4:18AM WRN leaks found: 2
>> Commit BLOQUEADO por el hook
```

## Usarlo en un repo de verdad

Hay dos formas de instalar el hook. Elige una.

**Hook manual.** No depende de nada más que Gitleaks, pero cada persona tiene
que copiarlo, porque `.git/hooks/` no se versiona:

```bash
cp hooks/pre-commit <tu-repo>/.git/hooks/pre-commit
chmod +x <tu-repo>/.git/hooks/pre-commit
```

**Framework pre-commit.** La configuración va en el repo, así que todo el
equipo usa el mismo hook y la misma versión:

```bash
cp pre-commit-config-ejemplo.yaml <tu-repo>/.pre-commit-config.yaml
cd <tu-repo>
pip install pre-commit
pre-commit install
```

En los dos casos, copia también `.gitleaks.toml` a la raíz del repo si quieres
reglas o excepciones propias, y añade el workflow de
`github-actions-ejemplo.yml` para que el escaneo no dependa de cada máquina.

## Comandos sueltos

```bash
# Lo que hace el hook: revisar solo lo que está en el index
gitleaks git --pre-commit --staged --redact --verbose

# Todo el historial del repo
gitleaks git --redact --verbose

# Solo los commits de una rama respecto a main
gitleaks git --redact --log-opts="origin/main..HEAD"

# Una carpeta cualquiera, aunque no sea un repo
gitleaks dir --redact ruta/

# Reporte en JSON o SARIF
gitleaks git --redact --report-format sarif --report-path gitleaks.sarif

# Baseline: anotar lo que ya hay y bloquear solo lo nuevo
gitleaks git --redact --report-path baseline.json
gitleaks git --redact --baseline-path baseline.json
```

## Tres formas de aceptar un falso positivo

| Forma | Dónde | Cuándo usarla |
| --- | --- | --- |
| `# gitleaks:allow` | Al final de la línea | Un caso aislado. Queda visible en la revisión de código. |
| `[[allowlists]]` | `.gitleaks.toml` | Una ruta o un patrón entero, como los datos de prueba. |
| `.gitleaksignore` | Raíz del repo | Un hallazgo concreto del historial, por su `Fingerprint`. |

## Qué hay que recordar

- **El hook avisa pronto, pero no es el control.** Vive en la máquina de cada persona, hay que instalarlo y se salta con `--no-verify`. El control que no se puede saltar es el escaneo en CI o en el servidor (push protection).
- **Borrar el archivo no borra el secreto.** Sigue en el historial y en cada clon. Si una credencial llegó a un commit publicado, hay que rotarla. Reescribir el historial no sustituye a la rotación.
- **Gitleaks busca patrones, no valida credenciales.** Encuentra lo que tiene un formato conocido o mucha entropía. Una contraseña como `verano2026` en un archivo cualquiera se le escapa, y por eso los formatos propios necesitan una regla.
- **Las excepciones son puntos ciegos.** Una ruta entera en `[[allowlists]]` deja de revisarse para siempre. Mejor estrechas y con su motivo en `description`.
- **`--redact` siempre.** Sin esa opción el secreto completo queda en la terminal, en los logs de CI y en los reportes.
- **Lo mejor es que el secreto no esté en un archivo.** Variables de entorno, Vault (ver [`vault/`](../vault/)) o archivos cifrados. Gitleaks es la red para cuando eso falla.
- **La herramienta también se fija por versión.** `instalar_gitleaks.sh` y el workflow comprueban el SHA-256 del binario, y el ejemplo de pre-commit apunta a un commit, no a un tag.

## Limpieza

```bash
rm -rf /tmp/gitleaks-demo.*   # repos de pruebas de run_demo.sh
rm -rf .bin                   # binario descargado por instalar_gitleaks.sh
```
