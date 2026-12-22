"""Recorre la demo de OAuth2 paso a paso contra los tres microservicios.

Uso (con los servicios ya levantados):
    python client_demo.py

Termina con código 0 solo si todos los pasos dan el resultado esperado.
"""

import base64
import hashlib
import json
import os
import secrets
import sys
from urllib.parse import parse_qs, urlparse

import requests

AUTH_URL = os.environ.get("AUTH_URL", "http://localhost:9000")
ORDERS_URL = os.environ.get("ORDERS_URL", "http://localhost:8001")
INVENTORY_URL = os.environ.get("INVENTORY_URL", "http://localhost:8002")
DEMO_CLI_SECRET = os.environ.get("DEMO_CLI_SECRET", "demo-cli-secret")
REDIRECT_URI = "http://localhost:8080/callback"

failures = 0


def step(title: str):
    print(f"\n=== {title} ===")


def check(description: str, resp: requests.Response, expected: int):
    global failures
    ok = resp.status_code == expected
    failures += not ok
    try:
        body = json.dumps(resp.json(), ensure_ascii=False)
    except ValueError:
        body = resp.text[:120]
    print(f"[{'OK' if ok else 'FALLO'}] {description}: HTTP {resp.status_code} (esperado {expected})")
    print(f"       {body[:300]}")


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def show_claims(token: str):
    """Decodifica el payload SIN verificar la firma, solo para mostrarlo."""
    payload = token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    print(f"       claims: {json.dumps(claims, ensure_ascii=False)}")


def client_credentials(scope: str) -> requests.Response:
    return requests.post(
        f"{AUTH_URL}/token",
        data={"grant_type": "client_credentials", "scope": scope},
        auth=("demo-cli", DEMO_CLI_SECRET),
        timeout=5,
    )


def main() -> int:
    step("1. Client credentials: demo-cli pide un token")
    resp = client_credentials("orders:read orders:write")
    check("POST /token", resp, 200)
    token = resp.json()["access_token"]
    show_claims(token)

    step("2. Llamar a orders-service con el token")
    check("POST /orders (orders-service reserva stock en inventory-service con su propio token)",
          requests.post(f"{ORDERS_URL}/orders", json={"item": "laptop", "qty": 1},
                        headers=bearer(token), timeout=10), 201)
    check("GET /orders", requests.get(f"{ORDERS_URL}/orders", headers=bearer(token), timeout=5), 200)

    step("3. Casos que deben ser rechazados")
    check("Sin token", requests.get(f"{ORDERS_URL}/orders", timeout=5), 401)

    head, payload, signature = token.split(".")
    tampered = ".".join([head, payload, signature[:-4] + ("AAAA" if signature[-4:] != "AAAA" else "BBBB")])
    check("Token con la firma manipulada",
          requests.get(f"{ORDERS_URL}/orders", headers=bearer(tampered), timeout=5), 401)

    check("Token de orders usado contra inventory (audiencia incorrecta)",
          requests.get(f"{INVENTORY_URL}/stock", headers=bearer(token), timeout=5), 401)

    read_only = client_credentials("orders:read").json()["access_token"]
    check("Token solo con orders:read intentando crear un pedido",
          requests.post(f"{ORDERS_URL}/orders", json={"item": "mouse", "qty": 1},
                        headers=bearer(read_only), timeout=5), 403)

    check("demo-cli pide un scope que no tiene asignado (inventory:write)",
          client_credentials("inventory:write"), 400)

    check("Secreto de cliente incorrecto",
          requests.post(f"{AUTH_URL}/token", data={"grant_type": "client_credentials"},
                        auth=("demo-cli", "incorrecto"), timeout=5), 401)

    inv_token = client_credentials("inventory:read").json()["access_token"]
    check("demo-cli lee el stock con inventory:read",
          requests.get(f"{INVENTORY_URL}/stock", headers=bearer(inv_token), timeout=5), 200)
    check("...pero no puede reservar (falta inventory:write)",
          requests.post(f"{INVENTORY_URL}/reserve", json={"item": "mouse", "qty": 1},
                        headers=bearer(inv_token), timeout=5), 403)

    step("4. Authorization code + PKCE: web-app actúa en nombre de alice")
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    authz_params = {
        "response_type": "code",
        "client_id": "web-app",
        "redirect_uri": REDIRECT_URI,
        "scope": "orders:read orders:write",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    check("GET /authorize (el navegador mostraría el formulario de login)",
          requests.get(f"{AUTH_URL}/authorize", params=authz_params, timeout=5), 200)

    # Simulamos al usuario enviando el formulario. No seguimos la redirección:
    # en la vida real el navegador volvería a la web-app con ?code=...&state=...
    resp = requests.post(f"{AUTH_URL}/authorize",
                         data={**authz_params, "username": "alice", "password": "wonderland"},
                         allow_redirects=False, timeout=5)
    check("POST /authorize con las credenciales de alice", resp, 302)
    callback = parse_qs(urlparse(resp.headers.get("Location", "")).query)
    code = callback.get("code", [""])[0]
    if callback.get("state", [""])[0] != state:
        print("[FALLO] el state devuelto no coincide")
        return 1
    print(f"       redirección a {REDIRECT_URI}?code={code[:8]}...&state=...")

    def exchange(code_verifier: str) -> requests.Response:
        return requests.post(f"{AUTH_URL}/token", timeout=5, data={
            "grant_type": "authorization_code", "client_id": "web-app", "code": code,
            "redirect_uri": REDIRECT_URI, "code_verifier": code_verifier,
        })

    resp = exchange(verifier)
    check("POST /token canjeando el código con el code_verifier", resp, 200)
    user_token = resp.json()["access_token"]
    show_claims(user_token)

    check("Reutilizar el mismo código (debe fallar: es de un solo uso)", exchange(verifier), 400)

    check("POST /orders en nombre de alice",
          requests.post(f"{ORDERS_URL}/orders", json={"item": "teclado", "qty": 2},
                        headers=bearer(user_token), timeout=10), 201)

    # Un atacante que intercepta el código pero no conoce el code_verifier.
    resp = requests.post(f"{AUTH_URL}/authorize",
                         data={**authz_params, "username": "alice", "password": "wonderland"},
                         allow_redirects=False, timeout=5)
    code = parse_qs(urlparse(resp.headers.get("Location", "")).query).get("code", [""])[0]
    check("Canjear un código robado con un code_verifier inventado (PKCE lo impide)",
          exchange("verifier-del-atacante"), 400)

    check("redirect_uri no registrada",
          requests.get(f"{AUTH_URL}/authorize",
                       params={**authz_params, "redirect_uri": "http://evil.example/cb"},
                       allow_redirects=False, timeout=5), 400)

    print(f"\n{'Todo correcto.' if not failures else f'{failures} paso(s) fallaron.'}")
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except requests.ConnectionError as exc:
        sys.exit(f"No se pudo conectar con los servicios. ¿Están levantados? ({exc.request.url})")
