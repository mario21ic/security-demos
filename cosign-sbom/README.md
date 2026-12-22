# Firma de imágenes Docker con Cosign y SBOM

Demo de cómo saber **quién publicó** una imagen y **qué lleva dentro** antes de ejecutarla.

- [Cosign](https://docs.sigstore.dev/cosign/) firma el digest de la imagen y guarda la firma en el mismo registry.
- [Syft](https://github.com/anchore/syft) genera el SBOM (*Software Bill of Materials*): la lista de paquetes de la imagen.
- Cosign **atesta** el SBOM: lo firma y lo une al digest, para que nadie pueda cambiar la lista ni pegarla a otra imagen.

```
  app/Dockerfile
       │ docker build + push
       ▼
  localhost:5050/tienda@sha256:c19d…  ◀──────────────┐
       │                                             │ referrers (OCI)
       ├── cosign sign ────▶ firma (cosign.key) ─────┤
       │                                             │
       └── syft ─▶ sbom.cdx.json                     │
                     └── cosign attest ─▶ SBOM firmado

  desplegar.sh:  cosign verify + cosign verify-attestation (cosign.pub)
                 ¿todo válido?  sí ─▶ docker run imagen@sha256:…
                                no ─▶ RECHAZADA
```

| Archivo | Rol |
| --- | --- |
| `app/` | App Flask mínima y su `Dockerfile`. Es la imagen que se firma. |
| `docker-compose.yml` | Registry local en `localhost:5050`. |
| `instalar_herramientas.sh` | Descarga Cosign y Syft en `./bin` y comprueba su SHA-256. |
| `run_demo.sh` | Recorre todo el ciclo, ataques incluidos. |
| `desplegar.sh` | Control de admisión: solo ejecuta imágenes firmadas y con SBOM atestado. |
| `comun.sh` | Variables compartidas por los dos scripts. |

## Cómo ejecutarla

Requiere Docker con Compose, `curl` y Python 3. Probada con Cosign v3.1.7 y Syft v1.58.0.

```bash
cd cosign-sbom
./instalar_herramientas.sh   # o instala cosign y syft por tu cuenta
./run_demo.sh
```

Si ya tienes `cosign` y `syft` en el `PATH`, el primer paso sobra. Los scripts usan primero lo que haya en `./bin`.

Todo lo que se genera queda en `out/` (llaves, SBOM, atestación). Para apagar el registry y borrar sus datos:

```bash
docker compose down -v
```

Si el puerto 5050 está ocupado:

```bash
export REGISTRY_PORT=5055
./run_demo.sh
```

## Qué demuestra `run_demo.sh`

| Paso | Resultado esperado | Por qué |
| --- | --- | --- |
| 1. Construir y subir | Un tag (`tienda:1.0.0`) y un digest (`sha256:…`) | El tag es una etiqueta que se puede mover; el digest identifica el contenido. |
| 2. Generar llaves | `out/cosign.key` y `out/cosign.pub` | La privada firma; la pública es lo único que necesita quien verifica. |
| 3. Firmar | La firma se sube al registry | Se firma el digest, con anotaciones (`equipo`, `commit`) que también quedan firmadas. |
| 4. Verificar | JSON con el digest firmado y las anotaciones | Cosign comprueba la firma con `cosign.pub`. |
| 5. SBOM con Syft | 45 paquetes: `apk` de Alpine y `pypi` de Python | Se generan dos formatos: CycloneDX y SPDX. |
| 6. Atestar el SBOM | La atestación se sube al registry | El SBOM va dentro de una declaración in-toto firmada que nombra el digest de la imagen. |
| 7. `cosign tree` | Dos artefactos cuelgan de la imagen | Firma y SBOM viajan con la imagen como *referrers* de OCI. |
| 8. Consultar el SBOM firmado | Versión de Flask, Werkzeug y OpenSSL | Ante una CVE nueva se responde "¿me afecta?" sin descargar ni ejecutar la imagen. |
| 9. Otra imagen con el mismo tag | `no signatures found` | El tag ahora apunta a otro digest, que nadie firmó. |
| 10. El atacante firma con su llave | La verificación sigue fallando | Tener *una* firma no basta: tiene que ser de la llave en la que confiamos. |
| 11. `desplegar.sh` | Rechaza el tag manipulado y ejecuta el digest original | El despliegue usa el digest que verificó, no el tag. |

## Probar a mano

Después de `run_demo.sh`:

```bash
export PATH="$PWD/bin:$PATH"
IMG=localhost:5050/tienda

# El digest bueno es el que aparece en el paso 1
cosign verify --key out/cosign.pub --rekor-threshold=0 $IMG@sha256:…
cosign tree $IMG@sha256:…

# Descargar el SBOM atestado y listar paquetes
cosign verify-attestation --key out/cosign.pub --rekor-threshold=0 --type cyclonedx $IMG@sha256:… \
  | python3 -c 'import sys, json, base64
p = json.loads(base64.b64decode(json.loads(sys.stdin.readline())["payload"]))["predicate"]
[print(c["name"], c["version"]) for c in p["components"] if c["type"] != "file"]'

# Ver el SBOM como tabla, o generarlo desde la imagen local
syft convert out/sbom.cdx.json -o table
syft scan docker:$IMG:1.0.0

# Control de admisión
./desplegar.sh $IMG:1.0.0          # rechazada: el tag apunta a la imagen manipulada
./desplegar.sh $IMG@sha256:…       # aceptada
```

El SBOM es también la entrada de un escáner de vulnerabilidades: ver la demo de [`trivy/`](../trivy/) (`trivy sbom out/sbom.cdx.json`).

## Ideas clave

- **Se firma el digest, no el tag.** Un tag se puede reasignar; por eso Cosign resuelve el tag a un digest y `desplegar.sh` ejecuta `imagen@sha256:…`.
- **La firma no dice que la imagen sea segura.** Dice que la publicó quien tiene la llave y que no cambió desde entonces. Una imagen firmada puede tener vulnerabilidades.
- **El SBOM dice qué hay, no si es vulnerable.** Es el inventario. Cruzarlo con una base de CVE es trabajo del escáner.
- **Atestar no es lo mismo que adjuntar.** Un SBOM suelto en el registry lo puede reemplazar cualquiera con permiso de escritura. La atestación va firmada y ligada a un digest concreto.
- **Verificar es obligatorio en el punto de uso.** Firmar no sirve de nada si quien despliega no verifica. En Kubernetes eso lo hace un controlador de admisión (Kyverno, Sigstore policy-controller) y no un script.
- **Las herramientas también son cadena de suministro.** `instalar_herramientas.sh` fija versiones y comprueba el SHA-256 de lo que descarga.

## Simplificaciones de la demo (no usar así en producción)

- **Llave en disco y sin contraseña.** En la vida real la llave vive en un KMS o un HSM (`cosign sign --key awskms://…`, o `pkcs11:` con la [Nitrokey](../nitrokey/) o [SoftHSM](../softhsm/)), o no existe: ver el punto siguiente.
- **Sin firma *keyless* ni registro de transparencia.** Lo habitual hoy es `cosign sign` sin llave: el CI se identifica por OIDC, Fulcio emite un certificado de minutos y la firma queda anotada en el registro público Rekor. Se verifica por identidad (`--certificate-identity`, `--certificate-oidc-issuer`) en lugar de por llave. Aquí se desactiva con una `signing-config` vacía y `--rekor-threshold=0` para que nada salga de tu máquina, a cambio de perder la auditoría pública de las firmas.
- **Registry sin TLS ni autenticación**, solo en `localhost`. Cualquiera puede mover el tag, que es justo lo que aprovecha el paso 9.
- **El SBOM se genera después de construir, analizando la imagen.** BuildKit puede generarlo durante el build (`docker buildx build --sbom=true --provenance=true`) junto con la procedencia SLSA.
- **La imagen base va por tag** (`python:3.13-alpine`). Para builds reproducibles se fija por digest.
- **`desplegar.sh` es un script.** Sirve para ver la idea; no impide que alguien haga `docker run` directo.
- Los flags son de Cosign 3. En Cosign 2 se usaban `--tlog-upload=false` al firmar e `--insecure-ignore-tlog` al verificar.
