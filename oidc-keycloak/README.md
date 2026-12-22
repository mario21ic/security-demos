# Demo de login con OpenID Connect y Keycloak

Una app web en Flask que no guarda contraseñas: delega el login en **Keycloak** mediante **OpenID Connect** (flujo Authorization Code con PKCE).

| Componente | Puerto | Papel |
|---|---|---|
| Keycloak | 8080 | **Proveedor de identidad (OP).** Muestra el formulario de login, autentica y emite los tokens. |
| `app.py` | 8000 | **Relying party (RP).** Redirige a Keycloak, valida el ID token y mantiene la sesión. |

```
  Navegador                      app.py :8000                     Keycloak :8080
      │  (1) GET /login               │                                 │
      │──────────────────────────────►│ genera state, nonce y PKCE      │
      │  (2) 302 a /auth?...state, nonce, code_challenge                │
      │────────────────────────────────────────────────────────────────►│
      │  (3) formulario de login: usuario y contraseña (solo los ve Keycloak)
      │◄───────────────────────────────────────────────────────────────►│
      │  (4) 302 a /callback?code=...&state=...                         │
      │──────────────────────────────►│ comprueba state                 │
      │                               │ (5) POST /token                 │
      │                               │     code + code_verifier + secreto
      │                               │────────────────────────────────►│
      │                               │ (6) id_token + access_token     │
      │                               │◄────────────────────────────────│
      │                               │ valida el ID token: firma (JWKS),
      │  (7) cookie de sesión         │ iss, aud, exp y nonce           │
      │◄──────────────────────────────│                                 │
```

La diferencia con la demo de [`oauth2/`](../oauth2): OAuth2 responde a "¿qué puede hacer este cliente?" con un access token; OpenID Connect añade encima "¿quién es el usuario?" con un **ID token**, un JWT firmado dirigido a la app.

## Qué se demuestra

- **Authorization Code + PKCE** escrito a mano en `app.py`, sin librería de OIDC, para ver cada paso.
- **Discovery**: la app obtiene todos los endpoints de `/.well-known/openid-configuration`.
- **Validación del ID token**: firma con las claves del JWKS, algoritmo fijado a RS256, `iss`, `aud`, `exp` y `nonce`.
- **state, nonce y PKCE**: qué ataque frena cada uno (CSRF, replay del token y robo del code).
- **Roles**: Keycloak añade los roles del realm al claim `roles` y la app exige `admin` en `/admin`.
- **UserInfo**: la app presenta el access token en `/userinfo` sin interpretarlo.
- **Logout completo**: se cierra la sesión local y también la de Keycloak (`end_session_endpoint`).
- **Realm como código**: `realm-demo.json` se importa al arrancar, sin tocar la consola.

### Usuarios y cliente de prueba

| Usuario | Contraseña | Roles |
|---|---|---|
| `alice` | `wonderland` | `user`, `admin` |
| `bob` | `builder` | `user` |

Cliente `demo-app` (confidencial, secreto `demo-app-secret`, PKCE S256 obligatorio, redirección permitida solo a `http://localhost:8000/callback`). Consola de administración de Keycloak: <http://localhost:8080> con `admin` / `admin`.

## Cómo ejecutarlo

### Opción A: Keycloak en Docker y la app en local

```bash
cd oidc-keycloak
docker compose up -d                 # Keycloak tarda unos 20 s en arrancar
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Abre <http://localhost:8000>, pulsa "Entrar con Keycloak" e inicia sesión como `alice` o `bob`.

### Opción B: todo con Docker Compose

```bash
cd oidc-keycloak
docker compose --profile app up --build -d
```

Dentro de Docker la app no llega a Keycloak por `localhost`, así que usa dos URL: la pública (`OIDC_ISSUER`, la que ve el navegador y la que aparece en `iss`) y la interna (`OIDC_INTERNAL_ISSUER=http://keycloak:8080/...`) para el canje del code, el JWKS y `/userinfo`. Keycloak lo permite con `KC_HOSTNAME_BACKCHANNEL_DYNAMIC=true`.

### Recorrido automático

Con Keycloak y la app levantados, `client_demo.py` hace los logins sin navegador y prueba los ataques:

```bash
python client_demo.py
```

```
3. alice (roles user y admin) inicia sesión
  [OK] Keycloak devuelve un code a /callback
  [OK] /profile muestra sus claims
  [OK] /admin permitido
4. bob (solo rol user) inicia sesión
  [OK] /profile permitido
  [OK] /admin denegado con 403
6. Ataques contra el callback
  [OK] callback sin login previo (CSRF) -> 400
  [OK] state manipulado -> 400
  [OK] code robado usado desde otro navegador -> 400
  [OK] reutilizar un callback ya consumido -> 400
7. Keycloak rechaza peticiones de autorización peligrosas
  [OK] redirect_uri no registrada -> 400
  [OK] sin PKCE -> error
```

Para parar: `docker compose --profile app down`.

## Probar a mano con curl

```bash
# Metadatos del proveedor y claves públicas
curl -s http://localhost:8080/realms/demo/.well-known/openid-configuration | python3 -m json.tool
curl -s http://localhost:8080/realms/demo/protocol/openid-connect/certs | python3 -m json.tool
```

## Estructura

```
oidc-keycloak/
├── app.py              # relying party: /login, /callback, /profile, /admin, /logout
├── client_demo.py      # recorrido completo con casos válidos y ataques
├── realm-demo.json     # realm "demo": cliente, roles, usuarios y mapper de roles
├── docker-compose.yml  # Keycloak (y la app con --profile app)
├── Dockerfile
└── requirements.txt
```

## Es una demo, no producción

- **HTTPS** en todo: aquí Keycloak corre con `start-dev` y `sslRequired: none`.
- Secretos, contraseñas de usuarios y del administrador fuera del repositorio; en `realm-demo.json` están en claro.
- Base de datos real para Keycloak (aquí es un fichero dentro del contenedor y se pierde al borrarlo).
- Sesiones de la app en un almacén compartido (aquí un diccionario en memoria), cookie `Secure`, refresh tokens y back-channel logout.
- En una app real conviene usar una librería de OIDC mantenida (por ejemplo Authlib) en lugar del flujo escrito a mano.
