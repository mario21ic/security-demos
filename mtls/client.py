"""Recorre el flujo normal y los intentos que mTLS debe rechazar.

Termina con código 1 si algún caso no da el resultado esperado.
"""
import http.client
import json
import os
import socket
import ssl
import sys
import threading
import urllib.request
from pathlib import Path

CERTS = Path(os.environ.get("CERTS_DIR", Path(__file__).parent / "certs"))
ORDERS_URL = os.environ.get("ORDERS_URL", "http://127.0.0.1:8080")
INVENTORY_PORT = int(os.environ.get("INVENTORY_PORT", "8443"))
IMPOSTOR_PORT = int(os.environ.get("IMPOSTOR_PORT", "8444"))

failures = 0


def report(name: str, expected: str, got: str, detail: str) -> None:
    global failures
    ok = expected == got
    failures += not ok
    print(f"\n[{'OK' if ok else 'FALLO'}] {name}")
    print(f"     esperado: {expected} | obtenido: {got}")
    print(f"     {detail}")


def client_context(ca: Path, cert: str | None) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.load_verify_locations(cafile=ca)
    if cert:
        ctx.load_cert_chain(CERTS / f"{cert}.crt", CERTS / f"{cert}.key")
    return ctx


def call_inventory(ctx: ssl.SSLContext, port: int = INVENTORY_PORT) -> tuple[str, str]:
    """Devuelve (resultado, detalle). El resultado es el status HTTP o 'TLS rechazado'."""
    conn = http.client.HTTPSConnection("localhost", port, context=ctx, timeout=5)
    try:
        conn.request("GET", "/stock/yubikey-5c")
        resp = conn.getresponse()
        return str(resp.status), resp.read().decode()
    except (ssl.SSLError, OSError) as exc:
        # En TLS 1.3 el servidor valida el certificado del cliente después de
        # que el cliente termina su parte del handshake, así que el rechazo
        # puede aparecer aquí como una alerta TLS al leer la respuesta.
        return "TLS rechazado", f"{type(exc).__name__}: {exc}"
    finally:
        conn.close()


def start_impostor() -> None:
    """Servidor falso que dice ser inventory, con certificado de la CA del atacante."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(CERTS / "rogue/inventory.crt", CERTS / "rogue/inventory.key")
    sock = socket.create_server(("127.0.0.1", IMPOSTOR_PORT))

    def serve() -> None:
        while True:
            conn, _ = sock.accept()
            try:
                with ctx.wrap_socket(conn, server_side=True) as tls:
                    tls.recv(4096)
                    tls.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}")
            except (ssl.SSLError, OSError):
                pass  # el cliente legítimo corta el handshake

    threading.Thread(target=serve, daemon=True).start()


def main() -> int:
    ca = CERTS / "ca.crt"

    with urllib.request.urlopen(f"{ORDERS_URL}/orders/1", timeout=5) as resp:
        body = json.loads(resp.read())
    seen = body.get("inventory_saw_client")
    report(
        "1. Flujo normal: orders consulta a inventory por mTLS",
        "200 como orders.demo.internal", f"{resp.status} como {seen}",
        json.dumps(body, ensure_ascii=False),
    )

    report("2. Cliente sin certificado", "TLS rechazado",
           *call_inventory(client_context(ca, None)))

    report("3. Certificado 'orders' firmado por la CA del atacante", "TLS rechazado",
           *call_inventory(client_context(ca, "rogue/orders")))

    report("4. Certificado válido de billing (servicio no autorizado)", "403",
           *call_inventory(client_context(ca, "billing")))

    report("5. Certificado válido de orders, llamada directa", "200",
           *call_inventory(client_context(ca, "orders")))

    start_impostor()
    report("6. Servidor impostor con certificado de otra CA", "TLS rechazado",
           *call_inventory(client_context(ca, "orders"), port=IMPOSTOR_PORT))

    print("\nTodos los casos dieron lo esperado." if not failures
          else f"\n{failures} caso(s) fallaron.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
