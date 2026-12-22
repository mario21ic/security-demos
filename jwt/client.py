"""Cliente de la demo: recorre el flujo feliz y varios ataques típicos a JWT.

Requiere auth_service.py (5001) y orders_service.py (5002) corriendo.
"""
import base64
import hashlib
import hmac
import json
import os
import sys
import time

import jwt
import requests

AUTH_URL = os.environ.get("AUTH_URL", "http://127.0.0.1:5001")
ORDERS_URL = os.environ.get("ORDERS_URL", "http://127.0.0.1:5002")

failures = 0


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64url_decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def login(username: str, password: str, **extra) -> str:
    resp = requests.post(
        f"{AUTH_URL}/login",
        json={"username": username, "password": password, **extra},
        timeout=5,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


def call(path: str, token: str | None = None) -> requests.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return requests.get(f"{ORDERS_URL}{path}", headers=headers, timeout=5)


def check(title: str, resp: requests.Response, expected: int) -> None:
    global failures
    ok = resp.status_code == expected
    failures += not ok
    print(f"[{'OK' if ok else 'FALLO'}] {title}")
    print(f"       HTTP {resp.status_code} (esperado {expected}) -> {resp.text.strip()}")


def tamper_payload(token: str, **changes) -> str:
    """Cambia claims sin volver a firmar (la firma original ya no coincide)."""
    header, payload, signature = token.split(".")
    claims = json.loads(b64url_decode(payload))
    claims.update(changes)
    return f"{header}.{b64url(json.dumps(claims).encode())}.{signature}"


def forge_alg_none(token: str, **changes) -> str:
    """Token sin firma con alg=none."""
    claims = jwt.decode(token, options={"verify_signature": False})
    claims.update(changes)
    kid = jwt.get_unverified_header(token)["kid"]
    header = b64url(json.dumps({"alg": "none", "typ": "JWT", "kid": kid}).encode())
    return f"{header}.{b64url(json.dumps(claims).encode())}."


def forge_hs256_with_public_key(token: str, **changes) -> str:
    """Confusión de algoritmos: firmar con HS256 usando la llave PÚBLICA como secreto."""
    jwk = requests.get(f"{AUTH_URL}/.well-known/jwks.json", timeout=5).json()["keys"][0]
    public_key = jwt.algorithms.RSAAlgorithm.from_jwk(jwk)
    from cryptography.hazmat.primitives import serialization

    pem = public_key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    claims = jwt.decode(token, options={"verify_signature": False})
    claims.update(changes)
    header = b64url(json.dumps({"alg": "HS256", "typ": "JWT", "kid": jwk["kid"]}).encode())
    signing_input = f"{header}.{b64url(json.dumps(claims).encode())}"
    signature = hmac.new(pem, signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{b64url(signature)}"


def main() -> int:
    print("== 1. Login en la app de autenticación ==")
    alice = login("alice", "alice123")
    print("Token de alice:\n ", alice)
    print("Header :", jwt.get_unverified_header(alice))
    print("Payload:", jwt.decode(alice, options={"verify_signature": False}))
    print("(el payload solo está codificado en base64url: cualquiera puede leerlo)\n")

    print("== 2. Uso legítimo del token en la API de pedidos ==")
    check("alice lee sus pedidos", call("/orders", alice), 200)
    check("alice (rol user) intenta entrar al endpoint de admin", call("/admin/orders", alice), 403)
    bob = login("bob", "bob123")
    check("bob (rol admin) entra al endpoint de admin", call("/admin/orders", bob), 200)

    print("\n== 3. Ataques que la API debe rechazar ==")
    check("sin token", call("/orders"), 401)
    check(
        "payload modificado (role=admin) con la firma original",
        call("/admin/orders", tamper_payload(alice, role="admin")),
        401,
    )
    check(
        "token sin firma con alg=none",
        call("/admin/orders", forge_alg_none(alice, role="admin")),
        401,
    )
    check(
        "confusión RS256->HS256 firmando con la llave pública",
        call("/admin/orders", forge_hs256_with_public_key(alice, role="admin")),
        401,
    )
    check(
        "token válido pero emitido para otra app (aud=billing-api)",
        call("/orders", login("alice", "alice123", audience="billing-api")),
        401,
    )
    short = login("alice", "alice123", ttl_seconds=1)
    time.sleep(2)
    check("token expirado (ttl de 1 segundo)", call("/orders", short), 401)

    print("\nResultado:", "todo se comportó como se esperaba" if not failures else f"{failures} fallo(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
