"""Servicio interno de ejemplo: solo escucha en la red privada (10.50.0.0/24)."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MARCA = "SOLO-INTRANET"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps(
            {
                "servicio": "intranet",
                "mensaje": f"{MARCA}: nóminas del mes",
                # Con el NAT del servidor VPN, aquí se ve 10.50.0.2.
                "te_veo_como": self.client_address[0],
            },
            ensure_ascii=False,
        ).encode() + b"\n"
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        print(f"{self.client_address[0]} {fmt % args}", flush=True)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
