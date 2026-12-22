"""Recorre la demo sin navegador, con un autenticador WebAuthn por software.

Hace de navegador y de llave a la vez: genera el par de claves, arma
clientDataJSON y authenticatorData y firma el challenge. Después intenta
cuatro ataques que el servidor debe rechazar.

En la vida real la clave privada vive en hardware (Secure Enclave, TPM,
Nitrokey...) y no se puede exportar. Aquí está en memoria solo para poder
ver cada paso.
"""
import hashlib
import json
import os
import secrets
import sys
from base64 import urlsafe_b64decode, urlsafe_b64encode

import cbor2
import requests
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

BASE = os.environ.get("BASE_URL", "http://localhost:8000")
ORIGIN = os.environ.get("ORIGIN", BASE)

# Bits de "flags" en authenticatorData
UP, UV, AT = 0x01, 0x04, 0x40  # usuario presente, usuario verificado, trae credencial


def b64url(data: bytes) -> str:
    return urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64url(text: str) -> bytes:
    return urlsafe_b64decode(text + "=" * (-len(text) % 4))


class SoftAuthenticator:
    """Una passkey ES256 (P-256) mínima, con attestation "none"."""

    def __init__(self):
        self.private_key = ec.generate_private_key(ec.SECP256R1())
        self.credential_id = secrets.token_bytes(32)
        self.sign_count = 0
        self.user_handle = None

    def _client_data(self, kind, challenge, origin):
        return json.dumps(
            {"type": kind, "challenge": challenge, "origin": origin, "crossOrigin": False}
        ).encode()

    def _auth_data(self, rp_id, flags, extra=b""):
        self.sign_count += 1
        return (
            hashlib.sha256(rp_id.encode()).digest()
            + bytes([flags])
            + self.sign_count.to_bytes(4, "big")
            + extra
        )

    def create(self, options, origin=ORIGIN):
        """Equivale a navigator.credentials.create()."""
        self.user_handle = unb64url(options["user"]["id"])
        numbers = self.private_key.public_key().public_numbers()
        cose_key = cbor2.dumps(
            {1: 2, 3: -7, -1: 1, -2: numbers.x.to_bytes(32, "big"), -3: numbers.y.to_bytes(32, "big")}
        )
        attested = (
            bytes(16)  # AAGUID a ceros: autenticador sin modelo declarado
            + len(self.credential_id).to_bytes(2, "big")
            + self.credential_id
            + cose_key
        )
        auth_data = self._auth_data(options["rp"]["id"], UP | UV | AT, attested)
        return {
            "id": b64url(self.credential_id),
            "rawId": b64url(self.credential_id),
            "type": "public-key",
            "response": {
                "clientDataJSON": b64url(
                    self._client_data("webauthn.create", options["challenge"], origin)
                ),
                "attestationObject": b64url(
                    cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data})
                ),
            },
        }

    def get(self, options, origin=ORIGIN, private_key=None):
        """Equivale a navigator.credentials.get()."""
        client_data = self._client_data("webauthn.get", options["challenge"], origin)
        auth_data = self._auth_data(options["rpId"], UP | UV)
        # Se firma authenticatorData || SHA-256(clientDataJSON): el challenge
        # y el origen quedan dentro de la firma.
        signature = (private_key or self.private_key).sign(
            auth_data + hashlib.sha256(client_data).digest(), ec.ECDSA(hashes.SHA256())
        )
        return {
            "id": b64url(self.credential_id),
            "rawId": b64url(self.credential_id),
            "type": "public-key",
            "response": {
                "clientDataJSON": b64url(client_data),
                "authenticatorData": b64url(auth_data),
                "signature": b64url(signature),
                "userHandle": b64url(self.user_handle),
            },
        }


failures = 0


def check(title, response, expected_status):
    global failures
    ok = response.status_code == expected_status
    failures += 0 if ok else 1
    body = response.json()
    detail = body.get("error") or body.get("username") or ""
    print(f"[{'OK' if ok else 'FALLO'}] {title}\n       HTTP {response.status_code} {detail}")


def main():
    username = "alice-" + secrets.token_hex(3)
    http = requests.Session()
    key = SoftAuthenticator()

    print(f"== Registro de {username} ==")
    options = http.post(f"{BASE}/register/options", json={"username": username}).json()
    print(f"       challenge: {options['challenge'][:24]}...  rp.id: {options['rp']['id']}")
    check("Registrar una passkey", http.post(f"{BASE}/register/verify", json=key.create(options)), 200)
    http.post(f"{BASE}/logout")

    print("\n== Lo que guarda el servidor ==")
    stored = http.get(f"{BASE}/debug/db").json()[username][0]
    print(f"       clave pública (COSE): {stored['public_key_cose'][:48]}...")
    print("       Ninguna contraseña ni secreto: robar esta base de datos no permite entrar.")

    print("\n== Inicio de sesión sin escribir el usuario ==")
    options = http.post(f"{BASE}/login/options", json={}).json()
    assertion = key.get(options)
    check("Iniciar sesión con la passkey", http.post(f"{BASE}/login/verify", json=assertion), 200)
    print(f"       /me -> {http.get(f'{BASE}/me').json()['username']}")
    http.post(f"{BASE}/logout")

    print("\n== Ataques ==")
    check(
        "Replay: reenviar la misma respuesta ya usada",
        http.post(f"{BASE}/login/verify", json=assertion),
        400,
    )

    options = http.post(f"{BASE}/login/options", json={}).json()
    check(
        "Phishing: la firma se hizo en otro origen (http://localhost.evil.example)",
        http.post(
            f"{BASE}/login/verify", json=key.get(options, origin="http://localhost.evil.example")
        ),
        401,
    )

    options = http.post(f"{BASE}/login/options", json={}).json()
    check(
        "Suplantación: mismo credential ID, firmado con otra clave privada",
        http.post(
            f"{BASE}/login/verify",
            json=key.get(options, private_key=ec.generate_private_key(ec.SECP256R1())),
        ),
        401,
    )

    key.sign_count = 0  # un clon que no conoce el contador real
    options = http.post(f"{BASE}/login/options", json={}).json()
    check(
        "Llave clonada: el contador de firmas retrocede",
        http.post(f"{BASE}/login/verify", json=key.get(options)),
        401,
    )

    other = requests.Session()
    check(
        "Robo de cuenta: registrar otra passkey sobre un usuario existente sin sesión",
        other.post(f"{BASE}/register/options", json={"username": username}),
        409,
    )

    print("\nTodo como se esperaba." if not failures else f"\n{failures} comprobaciones fallaron.")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
