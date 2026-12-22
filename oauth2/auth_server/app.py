"""Servidor de autorización OAuth2 (demo).

Emite access tokens JWT firmados con RS256 y publica su clave pública en un
endpoint JWKS para que los demás microservicios puedan validarlos sin
compartir ningún secreto.

Grants soportados:
  * client_credentials            -> servicio a servicio (sin usuario)
  * authorization_code + PKCE     -> en nombre de un usuario

ATENCIÓN: es una demo didáctica. Los clientes, usuarios y códigos viven en
memoria, la clave RSA se regenera en cada arranque y no hay HTTPS. No usar
tal cual en producción.
"""

import base64
import hashlib
import hmac
import os
import secrets
import time
import uuid
from urllib.parse import urlencode

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from flask import Flask, jsonify, redirect, render_template_string, request

ISSUER = os.environ.get("ISSUER", "http://localhost:9000")
TOKEN_TTL = int(os.environ.get("TOKEN_TTL", "300"))  # segundos
CODE_TTL = 60  # un authorization code dura muy poco y se usa una sola vez

# --- Clave de firma -------------------------------------------------------
# Se genera al arrancar. La parte privada nunca sale de este proceso; la
# pública se expone en /.well-known/jwks.json.
_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
KEY_ID = uuid.uuid4().hex
_public_jwk = jwt.algorithms.RSAAlgorithm.to_jwk(_private_key.public_key(), as_dict=True)
_public_jwk.update({"kid": KEY_ID, "use": "sig", "alg": "RS256"})

# --- Registro de scopes, clientes y usuarios ------------------------------
# Cada scope pertenece a una API (audience). El token solo será aceptado por
# los servicios que aparezcan en su claim "aud".
SCOPES = {
    "orders:read": "orders-service",
    "orders:write": "orders-service",
    "inventory:read": "inventory-service",
    "inventory:write": "inventory-service",
}

CLIENTS = {
    # Cliente confidencial: un script/backend que guarda su secreto.
    "demo-cli": {
        "secret": os.environ.get("DEMO_CLI_SECRET", "demo-cli-secret"),
        "grants": {"client_credentials"},
        "scopes": {"orders:read", "orders:write", "inventory:read"},
        "redirect_uris": set(),
    },
    # El microservicio de pedidos también es cliente: pide tokens para
    # hablar con el de inventario.
    "orders-service": {
        "secret": os.environ.get("ORDERS_CLIENT_SECRET", "orders-service-secret"),
        "grants": {"client_credentials"},
        "scopes": {"inventory:read", "inventory:write"},
        "redirect_uris": set(),
    },
    # Cliente público (SPA / app móvil): no tiene secreto, usa PKCE.
    "web-app": {
        "secret": None,
        "grants": {"authorization_code"},
        "scopes": {"orders:read", "orders:write"},
        "redirect_uris": {"http://localhost:8080/callback"},
    },
}

USERS = {"alice": "wonderland", "bob": "builder"}  # solo para la demo

# code -> datos de la autorización pendiente de canjear
_auth_codes: dict[str, dict] = {}

app = Flask(__name__)


# --- Utilidades -----------------------------------------------------------
def oauth_error(error: str, description: str, status: int = 400):
    resp = jsonify(error=error, error_description=description)
    resp.status_code = status
    resp.headers["Cache-Control"] = "no-store"
    if status == 401:
        resp.headers["WWW-Authenticate"] = 'Basic realm="oauth2-demo"'
    return resp


def resolve_scopes(client: dict, requested: str | None) -> list[str] | None:
    """Devuelve los scopes concedidos o None si se pidió alguno no permitido."""
    if not requested:
        return sorted(client["scopes"])
    wanted = requested.split()
    if not set(wanted) <= client["scopes"]:
        return None
    return sorted(set(wanted))


def issue_access_token(subject: str, client_id: str, scopes: list[str]) -> dict:
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "sub": subject,
        "aud": sorted({SCOPES[s] for s in scopes}),
        "client_id": client_id,
        "scope": " ".join(scopes),
        "iat": now,
        "exp": now + TOKEN_TTL,
        "jti": uuid.uuid4().hex,
    }
    token = jwt.encode(claims, _private_key, algorithm="RS256", headers={"kid": KEY_ID})
    resp = {
        "access_token": token,
        "token_type": "Bearer",
        "expires_in": TOKEN_TTL,
        "scope": claims["scope"],
    }
    return resp


def authenticate_client():
    """Identifica al cliente por HTTP Basic o por el cuerpo del formulario.

    Devuelve (client_id, client) o (None, None) si falla.
    """
    if request.authorization and request.authorization.type == "basic":
        client_id = request.authorization.username
        client_secret = request.authorization.password
    else:
        client_id = request.form.get("client_id")
        client_secret = request.form.get("client_secret")

    client = CLIENTS.get(client_id or "")
    if client is None:
        return None, None
    if client["secret"] is None:
        # Cliente público: no hay secreto que comprobar (PKCE hace ese papel).
        return client_id, client
    if not client_secret or not hmac.compare_digest(
        client_secret.encode(), client["secret"].encode()
    ):
        return None, None
    return client_id, client


def pkce_matches(verifier: str, challenge: str) -> bool:
    digest = hashlib.sha256(verifier.encode("ascii", "ignore")).digest()
    computed = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    return hmac.compare_digest(computed, challenge)


# --- Metadatos y claves ---------------------------------------------------
@app.get("/.well-known/oauth-authorization-server")
def metadata():
    return jsonify(
        issuer=ISSUER,
        authorization_endpoint=f"{ISSUER}/authorize",
        token_endpoint=f"{ISSUER}/token",
        jwks_uri=f"{ISSUER}/.well-known/jwks.json",
        grant_types_supported=["client_credentials", "authorization_code"],
        response_types_supported=["code"],
        code_challenge_methods_supported=["S256"],
        token_endpoint_auth_methods_supported=["client_secret_basic", "client_secret_post", "none"],
        scopes_supported=sorted(SCOPES),
    )


@app.get("/.well-known/jwks.json")
def jwks():
    return jsonify(keys=[_public_jwk])


# --- Authorization endpoint (authorization_code + PKCE) --------------------
LOGIN_PAGE = """<!doctype html>
<title>OAuth2 demo - Login</title>
<h1>Iniciar sesión</h1>
<p>La aplicación <b>{{ p.client_id }}</b> solicita acceso a: <code>{{ scope }}</code></p>
{% if error %}<p style="color:red">{{ error }}</p>{% endif %}
<form method="post">
  {% for k, v in p.items() %}<input type="hidden" name="{{ k }}" value="{{ v }}">{% endfor %}
  <label>Usuario <input name="username" autofocus></label><br>
  <label>Contraseña <input name="password" type="password"></label><br>
  <button type="submit">Entrar y autorizar</button>
</form>
"""

AUTHZ_PARAMS = ("response_type", "client_id", "redirect_uri", "scope", "state",
                "code_challenge", "code_challenge_method")


@app.route("/authorize", methods=["GET", "POST"])
def authorize():
    params = {k: request.values.get(k, "") for k in AUTHZ_PARAMS}

    # 1) Validar cliente y redirect_uri. Si fallan NO se redirige: nunca
    #    hay que enviar al usuario a una URL que no esté registrada.
    client = CLIENTS.get(params["client_id"])
    if client is None or "authorization_code" not in client["grants"]:
        return oauth_error("invalid_client", "Cliente desconocido o sin este grant")
    if params["redirect_uri"] not in client["redirect_uris"]:
        return oauth_error("invalid_request", "redirect_uri no registrada")

    def back_to_client(**extra):
        if params["state"]:
            extra["state"] = params["state"]
        return redirect(f"{params['redirect_uri']}?{urlencode(extra)}")

    # 2) El resto de errores sí se devuelven al cliente por redirección.
    if params["response_type"] != "code":
        return back_to_client(error="unsupported_response_type")
    if not params["code_challenge"] or params["code_challenge_method"] != "S256":
        return back_to_client(error="invalid_request",
                              error_description="PKCE con S256 es obligatorio")
    scopes = resolve_scopes(client, params["scope"])
    if scopes is None:
        return back_to_client(error="invalid_scope")

    if request.method == "GET":
        return render_template_string(LOGIN_PAGE, p=params, scope=" ".join(scopes), error=None)

    # 3) POST: autenticar al usuario.
    username = request.form.get("username", "")
    password = request.form.get("password", "")
    expected = USERS.get(username)
    if expected is None or not hmac.compare_digest(password.encode(), expected.encode()):
        page = render_template_string(LOGIN_PAGE, p=params, scope=" ".join(scopes),
                                      error="Usuario o contraseña incorrectos")
        return page, 401

    # 4) Emitir un código de un solo uso ligado a cliente, redirect_uri y PKCE.
    code = secrets.token_urlsafe(32)
    _auth_codes[code] = {
        "client_id": params["client_id"],
        "redirect_uri": params["redirect_uri"],
        "code_challenge": params["code_challenge"],
        "scopes": scopes,
        "user": username,
        "expires_at": time.time() + CODE_TTL,
    }
    return back_to_client(code=code)


# --- Token endpoint -------------------------------------------------------
@app.post("/token")
def token():
    client_id, client = authenticate_client()
    if client is None:
        return oauth_error("invalid_client", "Autenticación de cliente fallida", 401)

    grant_type = request.form.get("grant_type", "")
    if grant_type not in ("client_credentials", "authorization_code"):
        return oauth_error("unsupported_grant_type", "Grant no soportado")
    if grant_type not in client["grants"]:
        return oauth_error("unauthorized_client", "El cliente no puede usar este grant")

    if grant_type == "client_credentials":
        scopes = resolve_scopes(client, request.form.get("scope"))
        if scopes is None:
            return oauth_error("invalid_scope", "Scope no permitido para este cliente")
        # No hay usuario: el "sub" es el propio cliente.
        body = issue_access_token(subject=client_id, client_id=client_id, scopes=scopes)

    else:  # authorization_code
        # pop() garantiza el uso único: un segundo canje del mismo código falla.
        data = _auth_codes.pop(request.form.get("code", ""), None)
        if (
            data is None
            or data["expires_at"] < time.time()
            or data["client_id"] != client_id
            or data["redirect_uri"] != request.form.get("redirect_uri")
        ):
            return oauth_error("invalid_grant", "Código inválido, caducado o ya usado")
        if not pkce_matches(request.form.get("code_verifier", ""), data["code_challenge"]):
            return oauth_error("invalid_grant", "code_verifier no coincide (PKCE)")
        body = issue_access_token(subject=data["user"], client_id=client_id, scopes=data["scopes"])

    resp = jsonify(body)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/health")
def health():
    return jsonify(status="ok")


if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "9000")))
