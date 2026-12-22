# Identidad de workloads con SPIFFE/SPIRE: SVID rotados sin intervención

En [`mtls/`](../mtls/) los certificados se crean a mano con OpenSSL, duran un
año y alguien tiene que copiarlos a cada servicio y acordarse de renovarlos.
Aquí nadie reparte nada: cada servicio le pide su identidad a un socket local,
recibe un certificado que dura **60 segundos** y, antes de que venza, recibe
otro. Los procesos no se reinician y ninguna petición falla.

- **SPIFFE** es el estándar. Define el nombre de un workload (el *SPIFFE ID*,
  por ejemplo `spiffe://demo.internal/orders`), el documento que lo prueba (el
  *SVID*, aquí un certificado X.509 con ese nombre en el `subjectAltName`) y
  la *Workload API* para pedirlo.
- **SPIRE** es la implementación: un servidor que hace de CA y un agente por
  nodo que entrega los SVID.

```
        spire-server   CA del dominio demo.internal + entradas de registro
             ▲           "el contenedor con la etiqueta X es spiffe://demo.internal/X"
             │ el agente se presenta con un token de un solo uso (node attestation)
             │
        spire-agent    ve los procesos del host y consulta a Docker
             ▲
             │ Workload API: un socket Unix, sin credenciales.
             │ El agente mira el PID de quien llama, busca su contenedor,
             │ lee sus etiquetas y entrega el SVID que le corresponde
             │ (workload attestation). Antes de que venza, entrega otro.
     ┌───────┴────────────────────────────┐
     │                                    │
 spiffe-helper                       spiffe-helper
 escribe el SVID en /run/svid        escribe el SVID en /run/svid
     │                                    │
 orders_service.py ◀════ mTLS con los SVID ════▶ inventory_service.py
     ▲ :8080 HTTP                               :8443, autoriza solo a
     │                                          spiffe://demo.internal/orders
  demo.py (en tu máquina)
```

| Archivo | Rol |
| --- | --- |
| `docker-compose.yml` | SPIRE Server, SPIRE Agent, los workloads `orders` e `inventory`, y `billing` e `intruso` para las pruebas negativas. |
| `Dockerfile` | Dos imágenes: `spire` (servidor y agente) y `workload` (Python más `spiffe-helper`). Descarga los binarios oficiales y verifica su SHA-256. |
| `spire/server.conf`, `spire/agent.conf` | Configuración comentada de SPIRE. |
| `spire/init.sh` | Lo único "manual": registra los workloads y genera el token del agente. Corre una vez, en un contenedor de un solo uso. |
| `workload/spiffe_tls.py` | Arma el contexto TLS con el SVID y lo recarga cuando cambia. |
| `workload/inventory_service.py` | Servidor mTLS. Autoriza por SPIFFE ID. |
| `workload/orders_service.py` | Recibe HTTP y llama a inventory por mTLS, comprobando su SPIFFE ID. |
| `workload/cliente_directo.py` | Llama a inventory con la identidad del contenedor donde corre. |
| `demo.py` | Llama a orders durante 100 segundos y marca cada rotación. |
| `run_demo.sh` | Levanta todo, corre `demo.py` y las pruebas negativas. |

Los servicios solo usan la librería estándar de Python. En tu máquina hace
falta Docker con Compose v2 y Python 3.11 o superior.

## Cómo ejecutarla

```bash
cd spiffe-spire
./run_demo.sh
```

La primera vez construye las imágenes (descarga SPIRE 1.17.0 y spiffe-helper
0.12.4 desde GitHub). La demo completa tarda unos dos minutos. Para verla más
corta o más larga: `DURACION=45 ./run_demo.sh`.

Salida de la parte central (cada línea es una petición `orders -> inventory`):

```
t=  20s  200  orders …67B06121 (vence en  32s)   inventory …BF74C688 (vence en  32s)
t=  25s  200  orders …B036EA8C (vence en  56s)   inventory …2312A03A (vence en  56s)  <-- SVID nuevo de orders, SVID nuevo de inventory
t=  30s  200  orders …B036EA8C (vence en  51s)   inventory …2312A03A (vence en  51s)
...
Resumen
  Peticiones correctas: 20 de 20
  Rotaciones del SVID de orders: 3
  Rotaciones del SVID de inventory: 3
  Procesos sin reiniciar: orders lleva 97s arriba e inventory 97s
```

El número es el final del serial del certificado. Cambia más o menos cada 30
segundos, porque el agente renueva el SVID cuando le queda la mitad de su vida.

Para apagar y borrar el estado (la CA, el registro y el token):

```bash
docker compose down -v
```

## Qué demuestra

| Caso | Resultado | Por qué |
| --- | --- | --- |
| `orders` consulta a `inventory` durante 100 s | Siempre 200, con 3 certificados distintos por servicio | El agente renueva los SVID y los servicios los recargan sin reiniciarse. |
| `billing` llama a `inventory` | 403 | Tiene un SVID válido de la misma CA, pero su SPIFFE ID no está en `PERMITIDOS`. Autenticar no es autorizar. |
| `intruso` pide identidad | No recibe ningún SVID | Usa la misma imagen y el mismo socket que `billing`, pero no hay entrada de registro para su etiqueta. El agente anota `No identity issued ... registered=false`. |

## Para seguir probando a mano

Con el entorno levantado:

```bash
# El SVID de orders: sin nombre en el subject, la identidad va en la URI
docker compose exec -T orders cat /run/svid/svid.pem \
  | openssl x509 -noout -ext subjectAltName -dates

# Repítelo un minuto después: las fechas cambiaron y el proceso es el mismo
docker compose logs orders | grep rotado

# Lo que el servidor tiene registrado y los agentes que atestiguó
docker compose exec spire-server spire-server entry show
docker compose exec spire-server spire-server agent list

# Las pruebas negativas, una por una
docker compose run --rm billing
docker compose run --rm intruso

# Darle identidad al intruso y ver que entonces sí recibe SVID (y un 403)
docker compose exec spire-server spire-server entry create \
  -parentID spiffe://demo.internal/nodo-demo \
  -spiffeID spiffe://demo.internal/intruso \
  -selector docker:label:com.docker.compose.service:intruso
docker compose run --rm intruso

# Quitarle la identidad a billing: deja de recibir SVID en segundos
docker compose exec spire-server spire-server entry show -spiffeID spiffe://demo.internal/billing
docker compose exec spire-server spire-server entry delete -entryID <Entry ID>
```

## Ideas clave

- **No hay "secreto cero".** El workload no guarda contraseña, token ni llave
  para pedir su identidad. El agente lo reconoce por lo que *es* (su PID, su
  contenedor, sus etiquetas), datos que le dan el kernel y Docker, no el
  propio workload.
- **Dos atestaciones encadenadas.** Primero el nodo demuestra quién es ante
  el servidor (aquí con un token; en la nube, con la identidad de la
  instancia). Después el agente de ese nodo atestigua a cada workload.
- **La identidad es una URI, no un host.** El SVID no trae CN ni DNS. Por eso
  los servicios desactivan `check_hostname` y comparan el SPIFFE ID después
  del handshake. Da igual en qué IP o con qué nombre corra el contenedor.
- **Vida corta en lugar de revocación.** Con certificados de 60 segundos, una
  llave robada sirve como mucho un minuto. No hace falta CRL ni OCSP.
- **La llave privada nace y muere en el nodo.** La genera el agente para cada
  SVID y la entrega por el socket; aquí queda en un `tmpfs` y nunca toca el
  disco ni viaja por la red.
- **Rotar es recargar archivos.** `spiffe-helper` reemplaza los tres archivos
  y `spiffe_tls.py` arma un contexto TLS nuevo para la siguiente conexión.
  El bundle de CA se entrega y rota por el mismo camino.
- **Autenticar no es autorizar.** SPIRE dice *quién* es cada workload. Qué
  puede hacer lo sigue decidiendo cada servicio (`PERMITIDOS`) o una política
  aparte, como OPA.

## Simplificaciones de la demo (no usar así en producción)

- El nodo se atestigua con un **join token** guardado en un volumen. En
  producción se usa la identidad de la plataforma (`aws_iid`, `gcp_iit`,
  `k8s_psat`, `tpm`).
- El selector es la **etiqueta de Compose**: quien pueda lanzar contenedores
  en ese Docker puede ponerse la etiqueta `orders`. En producción se combinan
  selectores más difíciles de falsificar (el digest de la imagen, su firma con
  Cosign, la service account y el namespace en Kubernetes).
- El agente monta el **socket de Docker** y usa `pid: host`, que equivale a
  ser root en el host. Es lo que necesita para atestiguar, y por eso el agente
  es parte de la base de confianza del nodo.
- La **llave de la CA** está en disco sin proteger, con SQLite y un solo
  servidor. En producción iría en un KMS o HSM, o SPIRE sería una intermedia
  de la PKI de la empresa, con base de datos externa y alta disponibilidad.
- **60 segundos** de vida es para ver la rotación rápido. Lo habitual es una
  hora: con TTL tan cortos, una caída breve del servidor deja a los workloads
  sin identidad.
- Los servicios leen el SVID de **archivos** vía `spiffe-helper` para usar
  solo la librería estándar. Con una librería SPIFFE (`go-spiffe`,
  `py-spiffe`, `java-spiffe`) o con Envoy, el SVID se recibe por la Workload
  API y vive solo en memoria.
- `orders` expone HTTP sin TLS hacia el cliente final, para que el foco quede
  en la conexión entre servicios.
