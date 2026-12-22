"""Workload "inventory": servidor mTLS que autoriza por SPIFFE ID.

Dos controles distintos, igual que en la demo mtls/:

1. Autenticación, en el handshake: el cliente tiene que presentar un SVID
   firmado por la CA de SPIRE.
2. Autorización, en la aplicación: de los workloads del dominio, solo los de
   PERMITIDOS pueden consultar el stock.
"""
import json
import socket
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from spiffe_tls import DOMINIO, FuenteSVID, resumen, spiffe_id

PUERTO = 8443
PERMITIDOS = {f"{DOMINIO}/orders"}
STOCK = {"yubikey-5c": 12, "nitrokey-3": 4, "zymkey-4i": 0}

INICIO = time.time()
fuente = FuenteSVID("inventory")


class ServidorMTLS(ThreadingHTTPServer):
    daemon_threads = True

    def get_request(self) -> tuple[socket.socket, tuple]:
        # Cada conexión nueva se envuelve con el contexto vigente: así un
        # SVID rotado entra en uso sin reiniciar ni cerrar el puerto.
        conexion, origen = self.socket.accept()
        conexion.settimeout(10)
        # El handshake se hace en el hilo que atiende la petición.
        tls = fuente.servidor().wrap_socket(conexion, server_side=True, do_handshake_on_connect=False)
        return tls, origen

    def handle_error(self, request, client_address) -> None:
        # Handshakes fallidos (cliente sin SVID, de otra CA...): una línea basta.
        import sys

        print(f"[inventory] conexión rechazada de {client_address[0]}: {sys.exc_info()[1]}")


class Manejador(BaseHTTPRequestHandler):
    def responder(self, estado: int, cuerpo: dict) -> None:
        datos = json.dumps(cuerpo).encode()
        self.send_response(estado)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)

    def do_GET(self) -> None:
        # Si llegamos aquí, el handshake ya validó el SVID del cliente.
        cert = self.connection.getpeercert()
        cliente = spiffe_id(cert)
        if cliente not in PERMITIDOS:
            self.responder(403, {"error": f"{cliente} no está autorizado a leer el stock"})
            return
        sku = self.path.removeprefix("/stock/")
        if not self.path.startswith("/stock/") or sku not in STOCK:
            self.responder(404, {"error": "sku desconocido"})
            return
        self.responder(200, {
            "sku": sku,
            "stock": STOCK[sku],
            # El SVID con el que se presentó el cliente, visto desde aquí.
            "svid_del_cliente": resumen(cert),
            "inventory_segundos_arriba": round(time.time() - INICIO),
        })

    def log_message(self, formato: str, *args) -> None:
        print(f"[inventory] {spiffe_id(self.connection.getpeercert())} -> {formato % args}")


if __name__ == "__main__":
    fuente.servidor()
    print(f"[inventory] mTLS en :{PUERTO}, autorizados: {sorted(PERMITIDOS)}")
    ServidorMTLS(("0.0.0.0", PUERTO), Manejador).serve_forever()
