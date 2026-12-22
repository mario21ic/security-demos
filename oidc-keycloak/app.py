"""App web (relying party) que delega el login en Keycloak con OpenID Connect.

Implementa a mano el flujo Authorization Code + PKCE para que se vea cada paso:

  /login     genera state, nonce y PKCE y redirige a Keycloak
  /callback  comprueba state, canjea el code y valida el ID token
  /profile   página protegida: muestra los claims y llama a /userinfo
  /admin     página protegida que además exige el rol "admin"
  /logout    cierra la sesión local y la de Keycloak (RP-initiated logout)
"""
import base64
import hashlib
import html
import json
import os
import secrets
import time
from functools import wraps
from urllib.parse import urlencode

import jwt
import requests
from flask import Flask, abort, redirect, request, session

# URL pública del realm: es el "iss" que deben traer los tokens y lo que ve el navegador.
ISSUER = os.environ.get("OIDC_ISSUER", "http://localhost:8080/realms/demo")
# URL por la que ESTA app llega a Keycloak. Solo cambia dentro de Docker (http://keycloak:8080/...).
INTERNAL_ISSUER = os.environ.get("OIDC_INTERNAL_ISSUER", ISSUER)
CLIENT_ID = os.environ.get("OIDC_CLIENT_ID", "demo-app")
CLIENT_SECRET = os.environ.get("OIDC_CLIENT_SECRET", "demo-app-secret")
APP_URL = os.environ.get("APP_URL", "http://localhost:8000")
REDIRECT_URI = f"{APP_URL}/callback"
SCOPES = "openid profile email"

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

# Los tokens se guardan en el servidor; la cookie solo lleva un identificador de sesión.
SESSIONS = {}
_cache = {}


def discovery():
    """Metadatos del proveedor (.well-known/openid-configuration), descargados una vez."""
    if "meta" not in _cache:
        url = f"{INTERNAL_ISSUER}/.well-known/openid-configuration"
        meta = requests.get(url, timeout=5).json()
        if meta["issuer"] != ISSUER:
            raise RuntimeError(f"issuer inesperado: {meta['issuer']} (se esperaba {ISSUER})")
        _cache["meta"] = meta
        _cache["jwks"] = jwt.PyJWKClient(meta["jwks_uri"])
    return _cache["meta"]


def validate_id_token(id_token, nonce):
    """Firma (JWKS), iss, aud, exp y nonce. Si algo falla lanza jwt.InvalidTokenError."""
    meta = discovery()
    key = _cache["jwks"].get_signing_key_from_jwt(id_token).key
    claims = jwt.decode(
        id_token,
        key,
        algorithms=["RS256"],  # nunca aceptar el "alg" que diga el token
        issuer=meta["issuer"],
        audience=CLIENT_ID,
        options={"require": ["exp", "iat", "iss", "aud", "sub"]},
    )
    if not secrets.compare_digest(claims.get("nonce", ""), nonce):
        raise jwt.InvalidTokenError("nonce incorrecto")
    return claims


def current_user():
    data = SESSIONS.get(session.get("sid"))
    if data and data["claims"]["exp"] < time.time():  # la sesión local dura lo que el ID token
        SESSIONS.pop(session.pop("sid"), None)
        return None
    return data


def login_required(role=None):
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                return redirect("/login")
            if role and role not in user["claims"].get("roles", []):
                abort(403, f"Hace falta el rol '{role}'.")
            return view(user, *args, **kwargs)
        return wrapper
    return decorator


def page(title, body):
    return (
        f"<!doctype html><meta charset=utf-8><title>{html.escape(title)}</title>"
        "<body style='font-family:sans-serif;max-width:50rem;margin:2rem auto'>"
        f"<h1>{html.escape(title)}</h1>{body}"
        "<hr><a href='/'>Inicio</a> · <a href='/profile'>Perfil</a> · <a href='/admin'>Admin</a></body>"
    )


def pre(data):
    return f"<pre>{html.escape(json.dumps(data, indent=2, ensure_ascii=False))}</pre>"


@app.get("/")
def index():
    user = current_user()
    if not user:
        return page("Demo OIDC con Keycloak", "<p>No has iniciado sesión.</p><a href='/login'>Entrar con Keycloak</a>")
    name = html.escape(user["claims"].get("preferred_username", user["claims"]["sub"]))
    return page("Demo OIDC con Keycloak", f"<p>Hola, <b>{name}</b>.</p><a href='/logout'>Salir</a>")


@app.get("/login")
def login():
    # state: ata la respuesta a este navegador (anti-CSRF).
    # nonce: ata el ID token a esta petición (anti-replay).
    # PKCE:  ata el code a quien inició el flujo (anti-robo del code).
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    session["oidc"] = {"state": secrets.token_urlsafe(24), "nonce": secrets.token_urlsafe(24), "verifier": verifier}
    params = {
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPES,
        "state": session["oidc"]["state"],
        "nonce": session["oidc"]["nonce"],
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return redirect(f"{discovery()['authorization_endpoint']}?{urlencode(params)}")


@app.get("/callback")
def callback():
    pending = session.pop("oidc", None)  # de un solo uso
    if not pending or not secrets.compare_digest(request.args.get("state", ""), pending["state"]):
        abort(400, "state inválido: esta respuesta no corresponde a un login iniciado aquí.")
    if "error" in request.args:
        abort(400, f"Keycloak devolvió un error: {request.args['error']}")
    if "code" not in request.args:
        abort(400, "Falta el parámetro code.")

    # Canje del code, de servidor a servidor: aquí viajan el secreto del cliente y el verifier.
    resp = requests.post(
        discovery()["token_endpoint"],
        data={
            "grant_type": "authorization_code",
            "code": request.args["code"],
            "redirect_uri": REDIRECT_URI,
            "code_verifier": pending["verifier"],
        },
        auth=(CLIENT_ID, CLIENT_SECRET),
        timeout=5,
    )
    if resp.status_code != 200:
        abort(400, f"No se pudo canjear el code: {resp.text}")
    tokens = resp.json()

    try:
        claims = validate_id_token(tokens["id_token"], pending["nonce"])
    except jwt.InvalidTokenError as exc:
        abort(400, f"ID token inválido: {exc}")

    session.clear()  # sesión nueva tras autenticarse (evita session fixation)
    session["sid"] = secrets.token_urlsafe(24)
    SESSIONS[session["sid"]] = {
        "claims": claims,
        "id_token": tokens["id_token"],
        "access_token": tokens["access_token"],
    }
    return redirect("/profile")


@app.get("/profile")
@login_required()
def profile(user):
    # El access token no se interpreta aquí: se presenta a /userinfo, que es quien lo valida.
    userinfo = requests.get(
        discovery()["userinfo_endpoint"],
        headers={"Authorization": f"Bearer {user['access_token']}"},
        timeout=5,
    )
    body = "<h2>Claims del ID token (validado)</h2>" + pre(user["claims"])
    body += "<h2>Respuesta de /userinfo</h2>" + (pre(userinfo.json()) if userinfo.ok else f"<p>HTTP {userinfo.status_code}</p>")
    return page("Perfil", body)


@app.get("/admin")
@login_required(role="admin")
def admin(user):
    return page("Zona de administración", "<p>Solo la ven quienes tienen el rol <code>admin</code> en Keycloak.</p>")


@app.get("/logout")
def logout():
    data = SESSIONS.pop(session.get("sid"), None)
    session.clear()
    if not data:
        return redirect("/")
    # Además de la sesión local hay que cerrar la de Keycloak; si no, /login entraría sin pedir contraseña.
    params = {"id_token_hint": data["id_token"], "post_logout_redirect_uri": f"{APP_URL}/"}
    return redirect(f"{discovery()['end_session_endpoint']}?{urlencode(params)}")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.errorhandler(400)
@app.errorhandler(403)
def error(exc):
    return page(f"Error {exc.code}", f"<p>{html.escape(exc.description)}</p>"), exc.code


if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")))
