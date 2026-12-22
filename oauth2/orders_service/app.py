"""Microservicio de pedidos.

Juega los dos papeles de OAuth2 a la vez:
  * Resource server: protege /orders y valida los tokens que recibe.
  * Cliente: para reservar stock pide SU PROPIO token (client_credentials)
    y llama al microservicio de inventario. No reenvía el token del usuario.
"""

import itertools
import os

import requests
from flask import Flask, g, jsonify, request

from common.oauth import ResourceProtector, ServiceTokenClient

AUTH_URL = os.environ.get("AUTH_URL", "http://localhost:9000")
ISSUER = os.environ.get("ISSUER", AUTH_URL)
INVENTORY_URL = os.environ.get("INVENTORY_URL", "http://localhost:8002")

oauth = ResourceProtector(
    issuer=ISSUER,
    jwks_url=f"{AUTH_URL}/.well-known/jwks.json",
    audience="orders-service",
)

inventory_token = ServiceTokenClient(
    token_url=f"{AUTH_URL}/token",
    client_id="orders-service",
    client_secret=os.environ.get("ORDERS_CLIENT_SECRET", "orders-service-secret"),
    scope="inventory:write",  # mínimo privilegio: solo lo que necesita
)

app = Flask(__name__)
_orders: list[dict] = []
_ids = itertools.count(1)


@app.get("/orders")
@oauth.require_scope("orders:read")
def list_orders():
    return jsonify(orders=_orders)


@app.post("/orders")
@oauth.require_scope("orders:write")
def create_order():
    data = request.get_json(silent=True) or {}
    item, qty = data.get("item"), data.get("qty")
    if not isinstance(item, str) or isinstance(qty, bool) or not isinstance(qty, int) or qty <= 0:
        return jsonify(error="invalid_request", error_description="item y qty (>0) son obligatorios"), 400

    # Llamada servicio a servicio con el token propio de orders-service.
    try:
        resp = requests.post(
            f"{INVENTORY_URL}/reserve",
            json={"item": item, "qty": qty},
            headers={"Authorization": f"Bearer {inventory_token.get_token()}"},
            timeout=5,
        )
    except requests.RequestException:
        return jsonify(error="inventory_unavailable"), 502
    if resp.status_code in (404, 409):
        return jsonify(resp.json()), resp.status_code
    if resp.status_code != 200:
        return jsonify(error="inventory_error", upstream_status=resp.status_code), 502

    order = {
        "id": next(_ids),
        "item": item,
        "qty": qty,
        "created_by": g.token["sub"],        # usuario (o cliente) dueño del token
        "via_client": g.token["client_id"],  # aplicación que hizo la petición
        "inventory": resp.json(),
    }
    _orders.append(order)
    return jsonify(order), 201


@app.get("/health")
def health():
    return jsonify(status="ok")


if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8001")))
