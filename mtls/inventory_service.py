"""Servicio 1: inventario (servidor mTLS).

Solo habla HTTPS y exige que el cliente presente un certificado firmado por la
CA de la demo. Hay dos controles distintos:

1. Autenticación, en el handshake TLS: sin certificado válido de nuestra CA
   no llega ni una sola petición HTTP a este código.
2. Autorización, en la aplicación: de los servicios autenticados, solo los
   que están en ALLOWED_CLIENTS pueden consultar el stock.
"""
import json
import os
import ssl
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CERTS = Path(os.environ.get("CERTS_DIR", Path(__file__).parent / "certs"))
PORT = int(os.environ.get("INVENTORY_PORT", "8443"))
ALLOWED_CLIENTS = {"orders.demo.internal"}

STOCK = {"yubikey-5c": 12, "nitrokey-3": 4, "zymkey-4i": 0}


def build_tls_context() -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    # Identidad de este servicio: su certificado de servidor y su llave privada.
    ctx.load_cert_chain(CERTS / "inventory.crt", CERTS / "inventory.key")
    # Esto es lo que convierte TLS en mTLS: pedir certificado al cliente,
    # rechazar la conexión si no lo trae y aceptar solo los de NUESTRA CA
    # (no las CA públicas del sistema operativo).
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.load_verify_locations(cafile=CERTS / "ca.crt")
    return ctx


def client_identity(cert: dict) -> str | None:
    """Nombre del servicio cliente: el primer DNS del subjectAltName."""
    for kind, value in cert.get("subjectAltName", ()):
        if kind == "DNS":
            return value
    return None


class Handler(BaseHTTPRequestHandler):
    def reply(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        # Si llegamos aquí, el handshake ya validó el certificado del cliente.
        client = client_identity(self.connection.getpeercert())
        if client not in ALLOWED_CLIENTS:
            self.reply(403, {"error": f"'{client}' no está autorizado", "client": client})
            return
        sku = self.path.removeprefix("/stock/")
        if not self.path.startswith("/stock/") or sku not in STOCK:
            self.reply(404, {"error": "producto no encontrado", "client": client})
            return
        self.reply(200, {"sku": sku, "stock": STOCK[sku], "client": client})

    def log_message(self, fmt: str, *args) -> None:
        client = client_identity(self.connection.getpeercert() or {})
        sys.stderr.write(f"[inventory] cliente={client} {fmt % args}\n")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        exc = sys.exception()
        if isinstance(exc, (ssl.SSLError, ConnectionError)):
            # Handshake fallido: cliente sin certificado o firmado por otra CA.
            sys.stderr.write(f"[inventory] conexión rechazada en TLS: {exc}\n")
        else:
            super().handle_error(request, client_address)


def main() -> None:
    server = Server(("127.0.0.1", PORT), Handler)
    # El handshake se hace en el hilo de cada conexión (no en accept), para que
    # un cliente lento o inválido no bloquee a los demás.
    server.socket = build_tls_context().wrap_socket(
        server.socket, server_side=True, do_handshake_on_connect=False
    )
    print(f"[inventory] escuchando con mTLS en https://127.0.0.1:{PORT}", file=sys.stderr)
    server.serve_forever()


if __name__ == "__main__":
    main()
