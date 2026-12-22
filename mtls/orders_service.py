"""Servicio 2: pedidos (cliente mTLS).

Expone una API HTTP simple hacia fuera y, para saber el stock de cada pedido,
llama a inventory_service.py por mTLS presentando su propio certificado.
"""
import http.client
import json
import os
import ssl
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CERTS = Path(os.environ.get("CERTS_DIR", Path(__file__).parent / "certs"))
PORT = int(os.environ.get("ORDERS_PORT", "8080"))
INVENTORY_HOST = os.environ.get("INVENTORY_HOST", "localhost")
INVENTORY_PORT = int(os.environ.get("INVENTORY_PORT", "8443"))

ORDERS = {
    "1": {"id": 1, "customer": "alice", "sku": "yubikey-5c"},
    "2": {"id": 2, "customer": "bob", "sku": "zymkey-4i"},
}


def build_tls_context() -> ssl.SSLContext:
    # PROTOCOL_TLS_CLIENT ya activa CERT_REQUIRED y check_hostname: se valida
    # la cadena del servidor y que el certificado sea del host al que llamamos.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    # Confiamos solo en nuestra CA: un servidor con certificado de otra CA
    # (aunque sea una CA pública legítima) no es inventory.
    ctx.load_verify_locations(cafile=CERTS / "ca.crt")
    # La mitad "mutua": el certificado con el que este servicio se identifica.
    ctx.load_cert_chain(CERTS / "orders.crt", CERTS / "orders.key")
    return ctx


TLS_CONTEXT = build_tls_context()


def get_stock(sku: str) -> dict:
    conn = http.client.HTTPSConnection(
        INVENTORY_HOST, INVENTORY_PORT, context=TLS_CONTEXT, timeout=5
    )
    try:
        conn.request("GET", f"/stock/{sku}")
        resp = conn.getresponse()
        body = json.loads(resp.read())
        if resp.status != 200:
            raise RuntimeError(f"inventory respondió {resp.status}: {body.get('error')}")
        return body
    finally:
        conn.close()


class Handler(BaseHTTPRequestHandler):
    def reply(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        order = ORDERS.get(self.path.removeprefix("/orders/"))
        if not self.path.startswith("/orders/") or order is None:
            self.reply(404, {"error": "pedido no encontrado"})
            return
        try:
            inventory = get_stock(order["sku"])
        except (ssl.SSLError, OSError, RuntimeError) as exc:
            self.reply(502, {"error": f"no se pudo consultar inventory: {exc}"})
            return
        self.reply(200, {
            **order,
            "stock": inventory["stock"],
            # Cómo nos identificó inventory a partir de nuestro certificado.
            "inventory_saw_client": inventory["client"],
        })

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write(f"[orders] {fmt % args}\n")


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    server.daemon_threads = True
    print(f"[orders] escuchando en http://127.0.0.1:{PORT}", file=sys.stderr)
    server.serve_forever()


if __name__ == "__main__":
    main()
