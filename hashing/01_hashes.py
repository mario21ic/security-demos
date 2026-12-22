#!/usr/bin/env python3
"""Funciones hash de propósito general: MD5, SHA-1, SHA-2, SHA-3 y BLAKE2.

Muestra qué garantiza un hash (determinismo, efecto avalancha), qué tan rápido
es cada uno y por qué MD5 y SHA-1 ya no sirven cuando importan las colisiones.
Solo usa la librería estándar.
"""
import hashlib
import time

from common import tabla, titulo

ALGORITMOS = ["md5", "sha1", "sha256", "sha512", "sha3_256", "blake2b", "blake2s"]

ESTADO = {
    "md5": "ROTO: colisiones en segundos (2004)",
    "sha1": "ROTO: colisión práctica SHAttered (2017)",
    "sha256": "Seguro (SHA-2)",
    "sha512": "Seguro (SHA-2)",
    "sha3_256": "Seguro (SHA-3, construcción esponja)",
    "blake2b": "Seguro, pensado para 64 bits",
    "blake2s": "Seguro, pensado para 32 bits",
}


def bits_distintos(a: bytes, b: bytes) -> int:
    return sum(bin(x ^ y).count("1") for x, y in zip(a, b))


def demo_digests() -> None:
    titulo("1. El mismo mensaje con cada algoritmo")
    mensaje = b"Transferir 100 soles a Alice"
    print(f"Mensaje: {mensaje.decode()!r}\n")
    filas = []
    for nombre in ALGORITMOS:
        h = hashlib.new(nombre, mensaje)
        filas.append([nombre, f"{h.digest_size * 8} bits", h.hexdigest()[:32] + "...", ESTADO[nombre]])
    tabla(["Algoritmo", "Salida", "Digest (primeros 32 hex)", "Estado"], filas)
    repetido = hashlib.sha256(mensaje).hexdigest() == hashlib.sha256(mensaje).hexdigest()
    print(f"\nDeterminista (mismo mensaje, mismo hash): {repetido}")


def demo_avalancha() -> None:
    titulo("2. Efecto avalancha: cambiar un carácter cambia la mitad de los bits")
    a = b"Transferir 100 soles a Alice"
    b = b"Transferir 900 soles a Alice"
    print(f"A: {a.decode()!r}\nB: {b.decode()!r}\n")
    filas = []
    for nombre in ALGORITMOS:
        da, db = hashlib.new(nombre, a).digest(), hashlib.new(nombre, b).digest()
        total = len(da) * 8
        distintos = bits_distintos(da, db)
        filas.append([nombre, f"{distintos}/{total}", f"{100 * distintos / total:.0f} %"])
    tabla(["Algoritmo", "Bits distintos", "Porcentaje"], filas)


def demo_velocidad() -> None:
    titulo("3. Velocidad: están diseñados para ser RÁPIDOS")
    datos = b"\x00" * (16 * 1024 * 1024)
    filas = []
    for nombre in ALGORITMOS:
        inicio = time.perf_counter()
        hashlib.new(nombre, datos).digest()
        seg = time.perf_counter() - inicio
        filas.append([nombre, f"{len(datos) / seg / 1e6:,.0f} MB/s"])
    tabla(["Algoritmo", "Velocidad (1 núcleo)"], filas)
    print(
        "\nRápido es bueno para verificar archivos o firmar, y malo para contraseñas:\n"
        "un atacante puede probar millones de candidatas por segundo (ver 02_passwords.py)."
    )


# Par de mensajes de 128 bytes publicado por Wang y Yu (2004). Difieren en 6 bytes.
COLISION_A = bytes.fromhex(
    "d131dd02c5e6eec4693d9a0698aff95c2fcab58712467eab4004583eb8fb7f89"
    "55ad340609f4b30283e488832571415a085125e8f7cdc99fd91dbdf280373c5b"
    "d8823e3156348f5bae6dacd436c919c6dd53e2b487da03fd02396306d248cda0"
    "e99f33420f577ee8ce54b67080a80d1ec69821bcb6a8839396f9652b6ff72a70"
)
COLISION_B = bytes.fromhex(
    "d131dd02c5e6eec4693d9a0698aff95c2fcab50712467eab4004583eb8fb7f89"
    "55ad340609f4b30283e4888325f1415a085125e8f7cdc99fd91dbd7280373c5b"
    "d8823e3156348f5bae6dacd436c919c6dd53e23487da03fd02396306d248cda0"
    "e99f33420f577ee8ce54b67080280d1ec69821bcb6a8839396f965ab6ff72a70"
)


def demo_colision_md5() -> None:
    titulo("4. Colisión real en MD5: dos mensajes distintos, el mismo hash")
    diferentes = sum(1 for x, y in zip(COLISION_A, COLISION_B) if x != y)
    print(f"Los mensajes A y B miden {len(COLISION_A)} bytes y difieren en {diferentes} bytes.\n")
    tabla(
        ["Algoritmo", "hash(A)", "hash(B)", "¿Iguales?"],
        [
            [n, hashlib.new(n, COLISION_A).hexdigest()[:32], hashlib.new(n, COLISION_B).hexdigest()[:32],
             "SÍ, colisión" if hashlib.new(n, COLISION_A).digest() == hashlib.new(n, COLISION_B).digest() else "no"]
            for n in ["md5", "sha1", "sha256"]
        ],
    )
    print(
        "\nCon una colisión se puede hacer firmar un documento inofensivo y luego\n"
        "cambiarlo por otro con el mismo hash. Así se falsificó un certificado de CA en 2008."
    )


if __name__ == "__main__":
    demo_digests()
    demo_avalancha()
    demo_velocidad()
    demo_colision_md5()
