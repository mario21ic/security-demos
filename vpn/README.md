# VPN con WireGuard

Una VPN mete una red privada dentro de un túnel cifrado que viaja por una red
en la que no confías. **WireGuard** lo hace con muy pocas piezas: cada
participante tiene un par de llaves Curve25519, y la configuración consiste en
decir qué llave pública puede usar qué direcciones IP. No hay usuarios,
contraseñas ni certificados.

Esta demo arma un laboratorio con Docker Compose: un servicio interno que solo
vive en una red privada, un servidor VPN con una cara en cada red, un cliente
autorizado y un intruso.

```
        "Internet" 172.30.0.0/24                      red privada 10.50.0.0/24
 ┌───────────────────────────────────┐          ┌──────────────────────────────┐

  cliente  172.30.0.20 ══╗
  wg0 10.8.0.2           ║ UDP 51820 cifrado
                         ╠══════════════▶ servidor ─────────────▶ intranet
  intruso  172.30.0.66 ──╝ (sin respuesta) 172.30.0.10 │ 10.50.0.2    10.50.0.10:8080
  llave no registrada                      wg0 10.8.0.1           HTTP sin cifrar

                 túnel VPN 10.8.0.0/24: solo existe dentro de wg0
```

| Archivo | Rol |
| --- | --- |
| `docker-compose.yml` | Las dos redes y los contenedores `servidor`, `intranet`, `cliente` e `intruso`. |
| `Dockerfile` | Imagen única (Ubuntu 26.04) con `wireguard-tools`, `wireguard-go`, `tcpdump` y `curl`. |
| `scripts/generar_config.sh` | Genera las llaves y los tres `wg0.conf`. Corre una sola vez en el contenedor `init`. |
| `scripts/servidor.sh` | Levanta `wg0` en el servidor. |
| `scripts/capturar.sh` | Captura tráfico con `tcpdump` y busca un texto en él. |
| `intranet.py` | El servicio interno: un HTTP mínimo con la librería estándar de Python. |
| `run_demo.sh` | Levanta todo y recorre los cinco casos de abajo. |

Solo necesitas Docker con Compose v2. Las llaves se generan dentro de los
contenedores y se guardan en volúmenes de Docker, así que nada sensible queda
en la carpeta del repo.

Si el kernel del host trae WireGuard (Linux 5.6 o superior, y la VM de Docker
Desktop), se usa el módulo del kernel. Si no, `wg-quick` cae solo a
`wireguard-go`, la implementación en espacio de usuario; por eso los
contenedores reciben `/dev/net/tun`.

## Cómo ejecutarla

```bash
cd vpn
./run_demo.sh
```

Al terminar, el laboratorio queda levantado con la VPN del cliente activa.
Para apagarlo y borrar las llaves:

```bash
docker compose down -v
```

## Qué demuestra

| Caso | Resultado esperado | Por qué |
| --- | --- | --- |
| 1. Cliente sin VPN pide la intranet | Sin respuesta | `10.50.0.0/24` no es alcanzable desde la red pública. |
| 2. Cliente levanta `wg0` y pide la intranet | 200 | Su llave pública está en el servidor; `10.50.0.0/24` ahora sale por el túnel. |
| 3. Captura en la interfaz pública del servidor | Solo UDP ilegible | Todo va cifrado con ChaCha20-Poly1305. El mismo tráfico capturado en `wg0` muestra el HTTP en claro. |
| 4. Intruso con una llave no registrada | Sin respuesta, 0 handshakes | El servidor descarta en silencio lo que no venga de una llave conocida: ni siquiera confirma que hay un WireGuard escuchando. |
| 5. El servidor borra la llave del cliente | El cliente pierde el acceso al instante | Revocar es quitar una llave pública. No hay sesiones ni tokens que esperar a que caduquen. |

## Probar a mano

Con el laboratorio levantado:

```bash
# Estado del túnel: peers, último handshake y bytes transferidos
docker compose exec servidor wg show
docker compose exec cliente wg show

# La configuración del cliente (incluye su llave privada)
docker compose exec cliente cat /etc/wireguard/wg0.conf

# Bajar y subir la VPN del cliente
docker compose exec cliente wg-quick down wg0
docker compose exec cliente curl --max-time 3 http://10.50.0.10:8080/   # falla
docker compose exec cliente wg-quick up wg0
docker compose exec cliente curl http://10.50.0.10:8080/                # 200

# Ver los paquetes cifrados mientras el cliente navega (Ctrl+C para salir)
docker compose exec servidor tcpdump -n -A -i any udp port 51820

# Qué rutas añadió wg-quick en el cliente
docker compose exec cliente ip route
```

### Dar de alta un segundo cliente

Así se ve que añadir un peer es intercambiar llaves públicas y nada más:

```bash
# 1. El nuevo equipo genera su par de llaves (la privada no sale de él)
docker compose exec intruso sh -c 'wg genkey | tee /tmp/nueva.key | wg pubkey'

# 2. El administrador registra esa llave pública con su IP dentro de la VPN
docker compose exec servidor wg set wg0 peer <LLAVE_PUBLICA> allowed-ips 10.8.0.3/32
```

En el paso 3, el nuevo equipo escribe su `wg0.conf` con su llave privada,
`Address = 10.8.0.3/24` y el mismo bloque `[Peer]` del cliente (sin
`PresharedKey`), y ejecuta `wg-quick up wg0`.

## Ideas clave

- **La identidad es la llave pública.** El servidor no pregunta quién eres: si el paquete está cifrado con una llave que conoce, lo acepta, y si no, lo ignora.
- **`AllowedIPs` es a la vez tabla de rutas y control de acceso.** Al enviar, decide qué destinos van por el túnel y a qué peer. Al recibir, descarta cualquier paquete cuya IP de origen no esté en la lista de ese peer, así que un cliente autorizado tampoco puede hacerse pasar por otro.
- **Silencio ante desconocidos.** El puerto UDP 51820 no responde a nada que no pase la verificación criptográfica, por lo que un escaneo de puertos no distingue el servidor de un puerto cerrado.
- **Sin estado de conexión.** No hay "conectar" ni "desconectar": el handshake se hace solo cuando hay tráfico y las llaves de sesión se renuevan cada dos minutos (secreto perfecto hacia adelante). Por eso, en el caso 5, el cliente tarda unos segundos en volver después de ser autorizado de nuevo: tiene que notar el silencio y negociar otra vez.
- **Túnel dividido o completo.** Aquí el cliente solo envía por la VPN `10.8.0.0/24` y `10.50.0.0/24`. Con `AllowedIPs = 0.0.0.0/0` todo su tráfico saldría por el servidor.
- **La llave precompartida es opcional.** `PresharedKey` añade una capa simétrica al handshake para que el tráfico grabado hoy no pueda descifrarse si en el futuro se rompe Curve25519.

## Simplificaciones de la demo (no usar así en producción)

- Las tres configuraciones las genera un mismo contenedor. En la vida real cada equipo genera su llave privada y solo comparte la pública.
- El "Internet" es una red de Docker. Lo que impide llegar a la intranet sin VPN es el aislamiento entre redes de Docker, que hace el papel del firewall de la empresa.
- El servidor hace NAT hacia la red privada, así que la intranet ve todas las peticiones con la IP `10.50.0.2`. Para distinguir clientes en los logs se quita el NAT y se añade en la red privada una ruta a `10.8.0.0/24` por el servidor.
- No hay reglas de firewall dentro de la VPN: cualquier cliente autorizado llega a toda la red `10.50.0.0/24`. Lo normal es limitar con `iptables` o `nftables` qué puede alcanzar cada peer.
- Los contenedores corren como root con `NET_ADMIN`, necesario para crear interfaces y rutas.
- La intranet habla HTTP sin cifrar. La VPN protege el tramo hasta el servidor VPN, no el de dentro de la red privada.
