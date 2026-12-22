"""Llama a inventory directamente con el SVID de este contenedor.

Lo usan los servicios "billing" e "intruso" de las pruebas negativas. El
código es el mismo para los dos: lo que cambia es la identidad que el agente
SPIRE le da (o no) a cada contenedor.
"""
import http.client
import json
import ssl
import sys

from spiffe_tls import DIR_SVID, FuenteSVID, resumen

fuente = FuenteSVID("cliente")
yo = resumen(ssl._ssl._test_decode_cert(str(DIR_SVID / "svid.pem")))  # solo para mostrarlo
print(f"Mi SVID: {yo['spiffe_id']}")

conexion = http.client.HTTPSConnection("inventory", 8443, context=fuente.cliente(), timeout=5)
try:
    conexion.request("GET", "/stock/nitrokey-3")
    respuesta = conexion.getresponse()
    print(f"inventory respondió {respuesta.status}: {json.loads(respuesta.read())}")
except (OSError, ssl.SSLError) as error:
    print(f"inventory cortó la conexión: {error}")
    sys.exit(1)
finally:
    conexion.close()
