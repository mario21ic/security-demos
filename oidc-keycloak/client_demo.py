"""Recorre la demo sin navegador: hace el login como lo haría una persona y prueba los ataques.

Uso: python client_demo.py   (con Keycloak y app.py ya levantados)
"""
import os
import re
import sys
from html import unescape
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

import requests

APP = os.environ.get("APP_URL", "http://localhost:8000")
failures = 0


def check(desc, ok, detail=""):
    global failures
    failures += 0 if ok else 1
    print(f"  [{'OK' if ok else 'FALLO'}] {desc}" + (f"  ({detail})" if detail else ""))


def start_login(browser):
    """GET /login en la app. Devuelve la URL de Keycloak a la que nos redirige."""
    r = browser.get(f"{APP}/login", allow_redirects=False)
    return r.headers["Location"]


def submit_credentials(browser, authorize_url, username, password):
    """Abre el formulario de Keycloak y lo envía. Devuelve la redirección de vuelta a la app."""
    form = browser.get(authorize_url)
    # Keycloak marca sus cookies como Secure. Un navegador las envía igualmente a
    # http://localhost (lo considera contexto seguro); requests no, así que lo imitamos.
    for cookie in browser.cookies:
        cookie.secure = False
    action = re.search(r'<form[^>]*id="kc-form-login"[^>]*action="([^"]+)"', form.text)
    if not action:
        action = re.search(r'<form[^>]*action="([^"]+)"[^>]*id="kc-form-login"', form.text)
    if not action:
        return None
    r = browser.post(unescape(action.group(1)), data={"username": username, "password": password}, allow_redirects=False)
    return r.headers.get("Location")


def login(username, password):
    browser = requests.Session()
    back = submit_credentials(browser, start_login(browser), username, password)
    if back:
        browser.get(back)  # /callback: la app canjea el code y crea la sesión
    return browser, back


print("1. Sin sesión, las páginas protegidas mandan a /login")
r = requests.get(f"{APP}/profile", allow_redirects=False)
check("/profile redirige a /login", r.status_code == 302 and r.headers["Location"].endswith("/login"))

print("2. La petición de autorización lleva state, nonce y PKCE")
anon = requests.Session()
url = start_login(anon)
q = parse_qs(urlsplit(url).query)
check("response_type=code y scope openid", q["response_type"] == ["code"] and "openid" in q["scope"][0])
check("incluye state, nonce y code_challenge S256", all(k in q for k in ("state", "nonce", "code_challenge")) and q["code_challenge_method"] == ["S256"])

print("3. alice (roles user y admin) inicia sesión")
alice, back = login("alice", "wonderland")
check("Keycloak devuelve un code a /callback", bool(back) and "code=" in back)
r = alice.get(f"{APP}/profile", allow_redirects=False)
check("/profile muestra sus claims", r.status_code == 200 and "alice@example.com" in r.text)
check("/admin permitido", alice.get(f"{APP}/admin", allow_redirects=False).status_code == 200)

print("4. bob (solo rol user) inicia sesión")
bob, _ = login("bob", "builder")
check("/profile permitido", bob.get(f"{APP}/profile", allow_redirects=False).status_code == 200)
check("/admin denegado con 403", bob.get(f"{APP}/admin", allow_redirects=False).status_code == 403)

print("5. Contraseña incorrecta")
_, back = login("alice", "no-es-esta")
check("Keycloak no emite ningún code", back is None)

print("6. Ataques contra el callback")
r = requests.get(f"{APP}/callback", params={"code": "robado", "state": "inventado"})
check("callback sin login previo (CSRF) -> 400", r.status_code == 400)

victim = requests.Session()
back = submit_credentials(victim, start_login(victim), "bob", "builder")
parts = urlsplit(back)
forged = parse_qs(parts.query)
forged["state"] = ["manipulado"]
r = victim.get(urlunsplit(parts._replace(query=urlencode(forged, doseq=True))))
check("state manipulado -> 400", r.status_code == 400)

thief = requests.Session()
start_login(thief)  # el atacante no tiene ni el state ni el verifier de la víctima
r = thief.get(back)
check("code robado usado desde otro navegador -> 400", r.status_code == 400)

replay, back = login("bob", "builder")
r = replay.get(back)
check("reutilizar un callback ya consumido -> 400", r.status_code == 400)

print("7. Keycloak rechaza peticiones de autorización peligrosas")
base = urlsplit(url)
def authorize(**changes):
    params = {k: v[0] for k, v in q.items()} | changes
    params = {k: v for k, v in params.items() if v is not None}
    return requests.get(urlunsplit(base._replace(query=urlencode(params))), allow_redirects=False)
check("redirect_uri no registrada -> 400", authorize(redirect_uri="http://evil.example/callback").status_code == 400)
r = authorize(code_challenge=None, code_challenge_method=None)
check("sin PKCE -> error", r.status_code == 400 or "error=" in r.headers.get("Location", ""))

print("8. Logout")
r = alice.get(f"{APP}/logout", allow_redirects=False)
check("la app redirige al end_session_endpoint de Keycloak", "/protocol/openid-connect/logout" in r.headers.get("Location", ""))
alice.get(r.headers["Location"], allow_redirects=False)
check("sesión local cerrada", alice.get(f"{APP}/profile", allow_redirects=False).status_code == 302)
form = alice.get(start_login(alice))
check("Keycloak vuelve a pedir la contraseña", "kc-form-login" in form.text)

print("\nTodo correcto." if not failures else f"\n{failures} comprobaciones han fallado.")
sys.exit(1 if failures else 0)
