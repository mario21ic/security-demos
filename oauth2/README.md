# Demo de OAuth2 con microservicios en Python

Tres microservicios Flask que muestran OAuth 2.0 de extremo a extremo:

| Servicio | Puerto | Papel |
|---|---|---|
| `auth_server` | 9000 | **Servidor de autorización.** Emite access tokens JWT (RS256) y publica su clave pública en un JWKS. |
| `orders_service` | 8001 | **Resource server y cliente a la vez.** Protege `/orders` y, para reservar stock, pide su propio token y llama a inventario. |
| `inventory_service` | 8002 | **Resource server.** Protege `/stock` y `/reserve`. |

```
                      (1) POST /token
   demo-cli / web-app ───────────────────────────► auth_server :9000
          │                                          ▲        ▲
          │ (2) Bearer token (aud=orders-service)    │        │ JWKS (clave pública)
          ▼                                          │        │
   orders_service :8001 ── (3) POST /token ──────────┘        │
          │                    (client_credentials)           │
          │ (4) Bearer token propio (aud=inventory-service)   │
          ▼                                                   │
   inventory_service :8002 ───────────────────────────────────┘
```

## Qué se demuestra

- **Client credentials**: `demo-cli` y `orders-service` se autentican con su `client_id` y `client_secret` para obtener tokens sin usuario.
- **Authorization code + PKCE**: `web-app` (cliente público, sin secreto) obtiene un token en nombre de la usuaria `alice`.
- **Validación local del JWT**: los resource servers comprueban firma (JWKS), `iss`, `aud`, `exp` y `scope` sin llamar al servidor de autorización en cada petición.
- **Audiencias**: un token para `orders-service` no sirve contra `inventory-service`.
- **Scopes y mínimo privilegio**: `401` si el token no es válido, `403` si le falta el scope.
- **Servicio a servicio**: `orders-service` no reenvía el token del usuario; usa uno propio con solo `inventory:write`.

### Clientes y usuarios de prueba

| Cliente | Secreto | Grant | Scopes permitidos |
|---|---|---|---|
| `demo-cli` | `demo-cli-secret` | `client_credentials` | `orders:read`, `orders:write`, `inventory:read` |
| `orders-service` | `orders-service-secret` | `client_credentials` | `inventory:read`, `inventory:write` |
| `web-app` | (público, PKCE) | `authorization_code` | `orders:read`, `orders:write` |

Usuarios: `alice` / `wonderland` y `bob` / `builder`.

## Cómo ejecutarlo

### Opción A: en local

```bash
cd oauth2
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
./run_local.sh        # levanta los tres servicios, ejecuta la demo y los detiene
```

Para dejarlos levantados y probar a mano, cada uno en una terminal (desde `oauth2/`):

```bash
python -m auth_server.app
python -m inventory_service.app
python -m orders_service.app
python client_demo.py
```

### Opción B: con Docker Compose

```bash
cd oauth2
docker compose up --build -d
pip install requests && python client_demo.py
docker compose down
```

## Probar a mano con curl

```bash
# 1. Pedir un token (client credentials)
TOKEN=$(curl -s -u demo-cli:demo-cli-secret \
  -d grant_type=client_credentials -d scope="orders:read orders:write" \
  http://localhost:9000/token | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')

# 2. Crear y listar pedidos
curl -s -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"item":"laptop","qty":1}' http://localhost:8001/orders
curl -s -H "Authorization: Bearer $TOKEN" http://localhost:8001/orders

# 3. Sin token -> 401; contra inventario -> 401 (audiencia incorrecta)
curl -i http://localhost:8001/orders
curl -i -H "Authorization: Bearer $TOKEN" http://localhost:8002/stock

# Metadatos y claves públicas
curl -s http://localhost:9000/.well-known/oauth-authorization-server
curl -s http://localhost:9000/.well-known/jwks.json
```

El flujo authorization code también se puede ver en el navegador. Como `web-app` no existe de verdad, tras el login el navegador intentará abrir `http://localhost:8080/callback?code=...` y fallará, pero el `code` queda visible en la barra de direcciones. `client_demo.py` hace el flujo completo, incluido el canje del código.

## Estructura

```
oauth2/
├── auth_server/app.py        # /authorize, /token, JWKS y metadatos
├── orders_service/app.py     # API de pedidos (resource server + cliente)
├── inventory_service/app.py  # API de inventario (resource server)
├── common/oauth.py           # validación de tokens y cliente de client_credentials
├── client_demo.py            # recorrido completo con casos válidos y ataques
├── run_local.sh
├── Dockerfile
└── docker-compose.yml
```

## Es una demo, no producción

Para mantener el código corto y legible se han dejado fuera cosas imprescindibles en un sistema real:

- **HTTPS** en todos los servicios (OAuth2 lo exige).
- Secretos y contraseñas fuera del código, y almacenados con hash.
- Persistencia y **rotación de claves** (aquí la clave RSA se regenera en cada arranque, así que los tokens anteriores dejan de valer).
- Refresh tokens, revocación, pantalla de consentimiento, protección CSRF en el login y límite de intentos.
- Un servidor WSGI de verdad en lugar del servidor de desarrollo de Flask.

En producción lo habitual es usar un servidor de autorización ya probado (Keycloak, Auth0, Okta, etc.) en lugar de escribir uno propio.
