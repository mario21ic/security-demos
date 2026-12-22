"""App 2: API de pedidos (consumidor de JWT).

No conoce contraseñas ni la llave privada. Solo descarga la llave pública
del servicio de autenticación (JWKS) y verifica cada token que recibe.
"""
import os
from functools import wraps

import jwt
from flask import Flask, g, jsonify, request

ISSUER = os.environ.get("JWT_ISSUER", "http://127.0.0.1:5001")
JWKS_URL = os.environ.get("JWKS_URL", f"{ISSUER}/.well-known/jwks.json")
AUDIENCE = "orders-api"
PORT = int(os.environ.get("ORDERS_PORT", "5002"))

# Descarga y cachea las llaves públicas; busca la correcta según el "kid".
jwks_client = jwt.PyJWKClient(JWKS_URL, cache_keys=True)

ORDERS = {
    "alice": [{"id": 1, "item": "YubiKey 5C"}, {"id": 2, "item": "Nitrokey 3"}],
    "bob": [{"id": 3, "item": "Zymkey 4i"}],
}

app = Flask(__name__)


def verify_token(token: str) -> dict:
    signing_key = jwks_client.get_signing_key_from_jwt(token)
    return jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256"],  # lista fija: nunca confiar en el "alg" del token
        audience=AUDIENCE,     # el token debe haber sido emitido para ESTA app
        issuer=ISSUER,         # y por el emisor en el que confiamos
        options={"require": ["exp", "iat", "iss", "aud", "sub"]},
    )


def require_jwt(role: str | None = None):
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            header = request.headers.get("Authorization", "")
            scheme, _, token = header.partition(" ")
            if scheme.lower() != "bearer" or not token:
                return jsonify(error="falta el header Authorization: Bearer <token>"), 401
            try:
                g.claims = verify_token(token.strip())
            except jwt.ExpiredSignatureError:
                return jsonify(error="token expirado"), 401
            except jwt.PyJWKClientConnectionError:
                return jsonify(error="no se pudo obtener el JWKS del emisor"), 503
            except (jwt.InvalidTokenError, jwt.PyJWKClientError) as exc:
                return jsonify(error=f"token inválido: {exc}"), 401
            if role and g.claims.get("role") != role:
                return jsonify(error=f"se requiere el rol '{role}'"), 403
            return view(*args, **kwargs)

        return wrapper

    return decorator


@app.get("/orders")
@require_jwt()
def my_orders():
    user = g.claims["sub"]
    return jsonify(user=user, orders=ORDERS.get(user, []))


@app.get("/admin/orders")
@require_jwt(role="admin")
def all_orders():
    return jsonify(orders=ORDERS)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=PORT)
