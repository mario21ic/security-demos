# Escaneo de imágenes Docker con Trivy

Demo de cómo [Trivy](https://trivy.dev) encuentra problemas en una imagen
antes de publicarla. La misma app Flask se empaqueta de dos formas, una
descuidada y una corregida, y se escanean las dos para comparar.

```
  app/ ──▶ Dockerfile.vulnerable ──▶ trivy-demo:vulnerable ──┐
       └─▶ Dockerfile.fixed ───────▶ trivy-demo:fixed ───────┤
                                                             ▼
                              trivy image   CVE del sistema y de Python, secretos
                              trivy config  malas prácticas en el Dockerfile
                              --exit-code 1 puerta de calidad para CI
```

| Archivo | Rol |
| --- | --- |
| `app/app.py` | App Flask mínima. Es la misma en las dos imágenes. |
| `Dockerfile.vulnerable` | Base Debian 10 sin soporte, dependencias de 2018, copia toda la carpeta y corre como root. |
| `Dockerfile.fixed` | Base Alpine actual con `apk upgrade`, dependencias al día, copia archivo por archivo y usuario sin privilegios. |
| `run_demo.sh` | Construye las dos imágenes y ejecuta los seis pasos de la demo. |
| `resumen.py` | Lee los reportes JSON de Trivy y arma la tabla comparativa. |
| `.trivyignore.yaml` | Una excepción aceptada, con motivo y fecha de caducidad. |
| `github-actions-ejemplo.yml` | La misma puerta de calidad como workflow de GitHub Actions. |

## Cómo ejecutarla

Requisitos: Docker, `python3` y `openssl`. No hace falta instalar Trivy: si no
está en el `PATH`, el script lo ejecuta desde su imagen oficial.

```bash
cd trivy
./run_demo.sh
```

La primera vez tarda uno o dos minutos, porque Trivy descarga su base de datos
de vulnerabilidades (queda guardada en el volumen `trivy-demo-cache`).

El script genera `app/deploy_key.pem`, una llave privada de mentira que solo
existe en tu máquina. No está en el repo a propósito: un secreto subido a Git
es justo lo que esta demo enseña a detectar.

## Qué muestra cada paso

| Paso | Comando | Qué se ve |
| --- | --- | --- |
| 1 | `trivy image` sobre la vulnerable | Decenas de CVE altos y críticos en Debian 10, Flask, Jinja2 y Werkzeug, y la llave privada en `/app/deploy_key.pem`. |
| 2 | `trivy image` sobre la corregida | Sin secretos y con un solo hallazgo alto: una copia de `setuptools` que pip trae dentro. |
| 3 | `resumen.py` | Tabla con el total por severidad de las dos imágenes. |
| 4 | `trivy config` | `Dockerfile.vulnerable` falla la regla DS-0002 (no define `USER`, corre como root). `Dockerfile.fixed` pasa todas. |
| 5 | `trivy image --exit-code 1` | Las dos imágenes quedan bloqueadas. La corregida, solo por el hallazgo de `setuptools`. |
| 6 | Lo mismo con `--ignorefile` | La corregida pasa, porque ese hallazgo está aceptado en `.trivyignore.yaml`. La vulnerable sigue bloqueada. |

Los números exactos cambian con el tiempo: la base de datos de Trivy se
actualiza varias veces al día y aparecen CVE nuevos también para la imagen
corregida. Por eso el escaneo va en CI y no se hace una sola vez.

## Comandos sueltos

Con Trivy instalado, o anteponiendo
`docker run --rm -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy:0.77.0`:

```bash
# Todo lo que hay en la imagen
trivy image trivy-demo:vulnerable

# Solo lo grave que ya tiene arreglo publicado
trivy image --severity HIGH,CRITICAL --ignore-unfixed trivy-demo:vulnerable

# Solo secretos
trivy image --scanners secret trivy-demo:vulnerable

# El Dockerfile, sin construir nada
trivy config Dockerfile.vulnerable

# La carpeta de la app, sin construir nada: encuentra la llave antes del build
trivy fs --scanners vuln,secret app/
```

## Las cuatro correcciones

| Problema en `Dockerfile.vulnerable` | Corrección en `Dockerfile.fixed` |
| --- | --- |
| `FROM python:3.8-slim-buster`: Debian 10 ya no recibe parches | `FROM python:3.14-alpine` y `apk upgrade` |
| `Flask==1.0.2` y compañía, con CVE conocidos | `Flask==3.1.3` |
| `COPY app/ /app/` mete la llave privada en una capa | `COPY` de cada archivo necesario |
| Sin `USER`: el proceso corre como root | `USER demo` (uid 10001) y `HEALTHCHECK` |

## Ideas clave

- **La mayoría de los CVE vienen de la base, no de tu código.** Cambiar la imagen base elimina más hallazgos que cualquier otra corrección.
- **Una imagen limpia hoy no lo estará mañana.** Los CVE se publican después de construir la imagen. Hay que volver a escanear y reconstruir con regularidad.
- **Borrar un secreto en una capa posterior no lo quita.** Sigue en la capa anterior, y Trivy lo encuentra. Lo correcto es que nunca entre, y rotarlo si ya entró.
- **`--ignore-unfixed` hace útil la puerta.** Bloquear por CVE sin arreglo publicado solo frena al equipo, porque no hay nada que actualizar.
- **Las excepciones se documentan y caducan.** `.trivyignore.yaml` guarda el motivo en `statement` y una fecha en `expired_at`. Cuando pasa la fecha, el hallazgo vuelve a bloquear.
- **El escáner también es parte de la cadena de suministro.** En marzo de 2026 un atacante publicó Trivy 0.69.4 con malware y movió los tags de `trivy-action`. Por eso `run_demo.sh` fija la imagen de Trivy por digest (`@sha256:...`) y no solo por versión.

## Limpieza

```bash
docker rmi trivy-demo:vulnerable trivy-demo:fixed
docker volume rm trivy-demo-cache
```
