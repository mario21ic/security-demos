"""Microservicio de inventario (resource server).

Solo acepta tokens emitidos por el servidor de autorización, dirigidos a la
audiencia "inventory-service" y con el scope adecuado.
"""

import os
import threading

from flask import Flask, g, jsonify, request

from common.oauth import ResourceProtector

AUTH_URL = os.environ.get("AUTH_URL", "http://localhost:9000")
ISSUER = os.environ.get("ISSUER", AUTH_URL)

oauth = ResourceProtector(
    issuer=ISSUER,
    jwks_url=f"{AUTH_URL}/.well-known/jwks.json",
    audience="inventory-service",
)

app = Flask(__name__)
_lock = threading.Lock()
_stock = {"laptop": 5, "mouse": 20, "teclado": 10}


@app.get("/stock")
@oauth.require_scope("inventory:read")
def get_stock():
    return jsonify(stock=_stock)


@app.post("/reserve")
@oauth.require_scope("inventory:write")
def reserve():
    data = request.get_json(silent=True) or {}
    item, qty = data.get("item"), data.get("qty")
    if not isinstance(item, str) or isinstance(qty, bool) or not isinstance(qty, int) or qty <= 0:
        return jsonify(error="invalid_request", error_description="item y qty (>0) son obligatorios"), 400
    with _lock:
        if item not in _stock:
            return jsonify(error="not_found", error_description=f"No existe el producto {item}"), 404
        if _stock[item] < qty:
            return jsonify(error="out_of_stock", error_description="Stock insuficiente"), 409
        _stock[item] -= qty
        remaining = _stock[item]
    # reserved_by muestra QUIÉN llamó según el token: el servicio de pedidos,
    # no el usuario final.
    return jsonify(item=item, qty=qty, remaining=remaining, reserved_by=g.token["client_id"])


@app.get("/health")
def health():
    return jsonify(status="ok")


if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8002")))
