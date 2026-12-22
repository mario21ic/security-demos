# HashiCorp Vault con credenciales dinámicas

Demo de cómo una app deja de guardar la contraseña de la base de datos.
En su lugar se autentica en Vault y Vault le crea, en el momento, un usuario
de PostgreSQL único, con permisos mínimos y que caduca solo.

```
                 1. login con AppRole
   demo.py  ───────────────────────────────▶  Vault :8200
      │     ◀───────────────────────────────    │
      │        2. token de Vault (10 min)       │ 4. CREATE ROLE "v-approle-readonly-…"
      │                                         │    VALID UNTIL … IN ROLE app_readonly
      │     3. GET database/creds/readonly      │    (con la cuenta vault_admin)
      │ ───────────────────────────────────▶    ▼
      │     ◀───────────────────────────────  PostgreSQL :5432
      │        5. usuario + password + lease     ▲
      │                                          │
      └──────────────────────────────────────────┘
           6. se conecta con el usuario temporal
              (al caducar o revocar el lease, Vault hace DROP ROLE)
```

| Archivo | Rol |
| --- | --- |
| `docker-compose.yml` | PostgreSQL, Vault en modo dev y un contenedor `vault-init` que configura Vault y termina. |
| `postgres/init.sql` | Tabla `productos`, roles plantilla (`app_readonly`, `app_readwrite`) y la cuenta `vault_admin` que usa Vault. |
| `vault/setup.sh` | Activa el motor `database`, define los roles de Vault, la política y el AppRole de la app. |
| `vault/app-policy.hcl` | Política de la app: solo puede pedir credenciales de lectura. |
| `demo.py` | La "app". Recorre el ciclo de vida completo de una credencial dinámica. |
| `run_demo.sh` | Levanta todo, espera a que Vault quede configurado y corre `demo.py`. |

## Cómo ejecutarla

Requiere Docker con Compose y Python 3.10 o superior.

```bash
cd vault
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
./run_demo.sh
```

El entorno queda levantado para seguir probando. Para apagarlo y borrar todo:

```bash
docker compose down -v
```

Si el puerto 5432 ya está ocupado en tu máquina:

```bash
export PG_PORT=15432
./run_demo.sh
```

## Qué demuestra `demo.py`

| Paso | Resultado esperado | Por qué |
| --- | --- | --- |
| 1. Login con AppRole | Token de Vault con la política `app` | La app solo conoce su identidad en Vault, ninguna contraseña de base de datos. |
| 2. Pedir `database/creds/readonly` | Usuario `v-approle-readonly-…`, password y lease de 60 s | Vault ejecuta el `CREATE ROLE` en ese momento. |
| 3. `SELECT` e `INSERT` con ese usuario | `SELECT` funciona, `INSERT` da `permission denied` | El usuario hereda solo los permisos de `app_readonly`. |
| 4. Pedir credenciales otra vez | Otro usuario distinto | Cada instancia de la app tiene su propio usuario: se puede auditar y revocar por separado. |
| 5. Pedir `database/creds/readwrite` | HTTP 403 | La política de Vault no se lo permite a esta app. |
| 6. Renovar el lease | 120 s, y luego como máximo 5 min | Se puede alargar la vida, pero nunca más allá del `max_ttl` del rol. |
| 7. Revocar el lease | La sesión abierta se corta y el login falla | Vault cierra las conexiones y hace `DROP ROLE` de inmediato. |
| 8. Esperar sin renovar (rol `efimero`, 10 s) | El login falla y el usuario desaparece | Las credenciales caducan solas aunque nadie las revoque. |

## Probar a mano

El contenedor de Vault ya tiene `VAULT_ADDR` y el token raíz, así que el CLI funciona directo:

```bash
# Pedir credenciales de escritura como administrador
docker compose exec vault vault read database/creds/readwrite

# Usarlas desde tu máquina (cambia usuario y password por los que devolvió Vault)
psql "host=127.0.0.1 dbname=tienda user=v-token-readwrit-… password=…" \
  -c "INSERT INTO productos (nombre, precio) VALUES ('SoftHSM', 0)"

# Ver los usuarios que existen ahora en PostgreSQL
docker compose exec postgres psql -U postgres -d tienda -c '\du'

# Ver y revocar los leases vivos de un rol (por ejemplo, ante una fuga)
docker compose exec vault vault list sys/leases/lookup/database/creds/readwrite
docker compose exec vault vault lease revoke -prefix database/creds/readwrite
```

La interfaz web está en <http://127.0.0.1:8200> (token: `root`).

### Rotar la contraseña de `vault_admin`

La contraseña inicial de `vault_admin` está escrita en `postgres/init.sql` y en `vault/setup.sh`.
Con un solo comando Vault la cambia por una que solo él conoce:

```bash
docker compose exec vault vault write -f database/rotate-root/tienda
```

Desde ese momento `vault-admin-pass` deja de funcionar y ningún humano conoce la nueva.
Después de rotar, `vault-init` ya no puede volver a configurar la conexión: para empezar de cero usa `docker compose down -v`.

## Ideas clave

- **La app no guarda secretos de la base de datos.** Solo sabe autenticarse en Vault. No hay contraseña que filtrar en el repositorio, en una imagen o en un `.env`.
- **Credenciales de vida corta.** Una credencial robada sirve durante minutos, no durante años.
- **Un usuario por petición.** En los logs de PostgreSQL se ve qué instancia hizo qué, y se puede revocar una sola sin afectar al resto.
- **Revocación central.** Ante un incidente, `vault lease revoke -prefix` borra todos los usuarios emitidos para un rol.
- **Dos capas de mínimo privilegio.** La política de Vault decide qué rol puede pedir cada app; los `GRANT` de PostgreSQL deciden qué puede hacer ese rol.
- **La caducidad se aplica dos veces.** PostgreSQL rechaza el login después de `VALID UNTIL`, y Vault además borra el usuario cuando el lease expira.
- **Vault no es superusuario.** `vault_admin` solo puede crear roles, repartir las dos plantillas y cerrar sesiones.

## Simplificaciones de la demo (no usar así en producción)

- Vault corre en modo `-dev`: sin TLS, con los datos en memoria, ya abierto (unsealed) y con el token raíz fijo `root`. Al reiniciar el contenedor se pierde todo.
- El `role_id` y el `secret_id` del AppRole son fijos (`demo-app` / `demo-app-secret-id`). En la vida real el `secret_id` lo genera Vault, es de un solo uso o de vida corta y se entrega por un canal seguro; en Kubernetes o en la nube se usa la identidad de la plataforma en vez de AppRole.
- La conexión a PostgreSQL va sin TLS (`sslmode=disable`).
- Los TTL son de segundos o pocos minutos para que la demo sea rápida. Lo habitual es alrededor de una hora, con la app renovando el lease o pidiendo credenciales nuevas antes de que caduque.
- `demo.py` usa el token de Vault una sola vez. Una app real también tiene que renovar ese token o volver a hacer login.
- La imagen `hashicorp/vault` se distribuye bajo licencia BUSL. [OpenBao](https://openbao.org/) es un fork de código abierto con la misma API para este caso.
