"""App 1: servicio de autenticación (emisor de JWT).

- Genera un par de llaves RSA al arrancar (la privada nunca sale de este proceso).
- POST /login valida usuario/contraseña y devuelve un JWT firmado con RS256.
- GET /.well-known/jwks.json publica la llave pública para que otras apps
  puedan verificar los tokens sin compartir ningún secreto.
"""
import hmac
import os
import time
import uuid

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from flask import Flask, jsonify, request

ISSUER = os.environ.get("JWT_ISSUER", "http://127.0.0.1:5001")
PORT = int(os.environ.get("AUTH_PORT", "5001"))
MAX_TTL_SECONDS = int(os.environ.get("TOKEN_TTL_SECONDS", "300"))
ALLOWED_AUDIENCES = {"orders-api", "billing-api"}

# Usuarios de juguete. En una app real: base de datos + hash (argon2/bcrypt).
USERS = {
    "alice": {"password": "alice123", "role": "user"},
    "bob": {"password": "bob123", "role": "admin"},
}

PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
KEY_ID = uuid.uuid4().hex[:8]

app = Flask(__name__)


@app.post("/login")
def login():
    body = request.get_json(silent=True) or {}
    username = str(body.get("username", ""))
    password = str(body.get("password", ""))
    audience = body.get("audience", "orders-api")

    user = USERS.get(username)
    expected = user["password"] if user else ""
    if not hmac.compare_digest(password.encode(), expected.encode()) or not user:
        return jsonify(error="credenciales inválidas"), 401
    if audience not in ALLOWED_AUDIENCES:
        return jsonify(error="audience no permitida"), 400

    # ttl_seconds existe solo para poder demostrar la expiración rápidamente.
    try:
        ttl = int(body.get("ttl_seconds", MAX_TTL_SECONDS))
    except (TypeError, ValueError):
        return jsonify(error="ttl_seconds inválido"), 400
    ttl = max(1, min(ttl, MAX_TTL_SECONDS))

    now = int(time.time())
    claims = {
        "iss": ISSUER,          # quién emitió el token
        "sub": username,        # a quién representa
        "aud": audience,        # para qué app es válido
        "iat": now,             # cuándo se emitió
        "exp": now + ttl,       # cuándo expira
        "jti": uuid.uuid4().hex,  # identificador único del token
        "role": user["role"],   # claim propio de la demo
    }
    token = jwt.encode(claims, PRIVATE_KEY, algorithm="RS256", headers={"kid": KEY_ID})
    return jsonify(access_token=token, token_type="Bearer", expires_in=ttl)


@app.get("/.well-known/jwks.json")
def jwks():
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(PRIVATE_KEY.public_key(), as_dict=True)
    jwk.update(kid=KEY_ID, use="sig", alg="RS256")
    return jsonify(keys=[jwk])


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=PORT)
