"""Workload "orders": recibe HTTP del cliente final y llama a inventory por mTLS.

Para hablar con inventory no tiene contraseña, API key ni certificado
repartido a mano: usa el SVID que le dio el agente SPIRE, y comprueba que al
otro lado esté de verdad spiffe://demo.internal/inventory.
"""
import http.client
import json
import ssl
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from spiffe_tls import DOMINIO, FuenteSVID, resumen, spiffe_id

PUERTO = 8080
INVENTORY = ("inventory", 8443)
INVENTORY_ID = f"{DOMINIO}/inventory"
PEDIDOS = {"1": "nitrokey-3", "2": "yubikey-5c", "3": "zymkey-4i"}

INICIO = time.time()
fuente = FuenteSVID("orders")


def consultar_stock(sku: str) -> tuple[int, dict, dict]:
    """Devuelve (estado HTTP, respuesta de inventory, SVID que presentó inventory)."""
    conexion = http.client.HTTPSConnection(*INVENTORY, context=fuente.cliente(), timeout=5)
    try:
        conexion.connect()
        cert = conexion.sock.getpeercert()
        # El handshake solo dice "lo firmó la CA de SPIRE". Falta comprobar
        # que es inventory y no otro workload del mismo dominio.
        if spiffe_id(cert) != INVENTORY_ID:
            raise ssl.SSLError(f"esperaba {INVENTORY_ID} y respondió {spiffe_id(cert)}")
        conexion.request("GET", f"/stock/{sku}")
        respuesta = conexion.getresponse()
        return respuesta.status, json.loads(respuesta.read()), resumen(cert)
    finally:
        conexion.close()


class Manejador(BaseHTTPRequestHandler):
    def responder(self, estado: int, cuerpo: dict) -> None:
        datos = json.dumps(cuerpo).encode()
        self.send_response(estado)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)

    def do_GET(self) -> None:
        pedido = self.path.removeprefix("/orders/")
        if not self.path.startswith("/orders/") or pedido not in PEDIDOS:
            self.responder(404, {"error": "pedido desconocido"})
            return
        sku = PEDIDOS[pedido]
        try:
            estado, stock, svid_inventory = consultar_stock(sku)
        except (OSError, ssl.SSLError, ValueError) as error:
            self.responder(502, {"error": f"no pude hablar con inventory: {error}"})
            return
        if estado != 200:
            self.responder(502, {"error": "inventory rechazó la consulta", "detalle": stock})
            return
        self.responder(200, {
            "pedido": pedido,
            "sku": sku,
            "stock": stock["stock"],
            "svid_orders": stock["svid_del_cliente"],
            "svid_inventory": svid_inventory,
            "orders_segundos_arriba": round(time.time() - INICIO),
            "inventory_segundos_arriba": stock["inventory_segundos_arriba"],
        })

    def log_message(self, formato: str, *args) -> None:
        pass


if __name__ == "__main__":
    fuente.cliente()
    print(f"[orders] HTTP en :{PUERTO}, llama a inventory por mTLS")
    ThreadingHTTPServer(("0.0.0.0", PUERTO), Manejador).serve_forever()
