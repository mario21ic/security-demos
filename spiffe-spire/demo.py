#!/usr/bin/env python3
"""Llama a orders durante un rato y muestra cómo cambian los SVID.

Cada petición pasa por orders -> (mTLS) -> inventory. La respuesta trae el
SVID que cada servicio le presentó al otro. Cuando el número de serie cambia,
SPIRE rotó el certificado: nadie ejecutó nada y los procesos siguen arriba.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

URL = f"http://127.0.0.1:{os.environ.get('ORDERS_PORT', '8080')}/orders/1"
DURACION = int(os.environ.get("DURACION", "100"))
INTERVALO = int(os.environ.get("INTERVALO", "5"))


def pedir() -> dict:
    with urllib.request.urlopen(URL, timeout=10) as respuesta:
        return json.load(respuesta)


def esperar_servicios(limite: int = 60) -> None:
    """Los workloads arrancan cuando reciben su primer SVID; puede tardar unos segundos."""
    tope = time.time() + limite
    while True:
        try:
            pedir()
            return
        except (urllib.error.URLError, OSError, ValueError) as error:
            if time.time() > tope:
                sys.exit(f"orders no responde en {URL}: {error}")
            time.sleep(1)


def describir(svid: dict) -> str:
    nombre = svid["spiffe_id"].rsplit("/", 1)[-1]
    return f"{nombre} …{svid['serial'][-8:]} (vence en {svid['expira'] - time.time():3.0f}s)"


def main() -> int:
    print(f"Llamando a {URL} cada {INTERVALO}s durante {DURACION}s.")
    print("Cada línea es una petición orders -> inventory por mTLS.\n")
    esperar_servicios()
    inicio = time.time()
    seriales: dict[str, str] = {}
    rotaciones = {"orders": 0, "inventory": 0}
    bien = mal = 0
    ultima: dict = {}

    while True:
        t = time.time() - inicio
        try:
            ultima = pedir()
        except (urllib.error.URLError, OSError, ValueError) as error:
            mal += 1
            detalle = error.read().decode() if isinstance(error, urllib.error.HTTPError) else error
            print(f"t={t:4.0f}s  ERROR  {detalle}")
        else:
            bien += 1
            notas = []
            for nombre in ("orders", "inventory"):
                serial = ultima[f"svid_{nombre}"]["serial"]
                if nombre in seriales and seriales[nombre] != serial:
                    rotaciones[nombre] += 1
                    notas.append(f"SVID nuevo de {nombre}")
                seriales[nombre] = serial
            marca = f"  <-- {', '.join(notas)}" if notas else ""
            print(
                f"t={t:4.0f}s  200  {describir(ultima['svid_orders'])}"
                f"   {describir(ultima['svid_inventory'])}{marca}"
            )
        if t + INTERVALO > DURACION:
            break
        time.sleep(INTERVALO)

    print("\nResumen")
    print(f"  Peticiones correctas: {bien} de {bien + mal}")
    for nombre, veces in rotaciones.items():
        print(f"  Rotaciones del SVID de {nombre}: {veces}")
    if ultima:
        print(
            f"  Procesos sin reiniciar: orders lleva {ultima['orders_segundos_arriba']}s arriba"
            f" e inventory {ultima['inventory_segundos_arriba']}s"
        )
    if mal or not all(rotaciones.values()):
        print("\nALGO FALLÓ: hubo errores o algún SVID no rotó.")
        return 1
    print("\nLos certificados cambiaron solos y ninguna petición falló.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
