#!/usr/bin/env python3
"""App de juguete que consume los secretos ya descifrados por SOPS.

Dos formas de recibirlos, ninguna deja el secreto en claro en el disco:

  sops exec-file --output-type json secretos.enc.yaml 'python3 app.py {}'
      SOPS descifra a una tubería con nombre (FIFO) y pasa su ruta en {}.

  sops exec-env app.enc.env 'python3 app.py'
      SOPS descifra y pone cada clave como variable de entorno del proceso.
"""
import json
import os
import sys


def enmascarar(valor: str) -> str:
    """Muestra solo el inicio: una app real nunca imprime sus secretos."""
    return valor[:6] + "*" * (len(valor) - 6)


def main() -> None:
    if len(sys.argv) > 1:
        with open(sys.argv[1], encoding="utf-8") as archivo:
            config = json.load(archivo)
        origen = "archivo descifrado al vuelo"
        entorno = config["app"]["entorno"]
        password = config["db"]["password"]
        token = config["api"]["token"]
    else:
        origen = "variables de entorno"
        try:
            entorno = os.environ["APP_ENTORNO"]
            password = os.environ["DB_PASSWORD"]
            token = os.environ["API_TOKEN"]
        except KeyError as falta:
            sys.exit(f"Falta la variable {falta}. Ejecuta la app con sops exec-env.")

    print(f"  app arrancada con secretos desde: {origen}")
    print(f"  entorno     = {entorno}")
    print(f"  db.password = {enmascarar(password)}")
    print(f"  api.token   = {enmascarar(token)}")


if __name__ == "__main__":
    main()
