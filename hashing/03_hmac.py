#!/usr/bin/env python3
"""HMAC y hashes con llave: autenticar mensajes con un secreto compartido.

Muestra por qué un hash solo no autentica, el ataque de extensión de longitud
contra sha256(secreto + mensaje), y cómo HMAC, SHA-3 y BLAKE2 lo evitan.
Solo usa la librería estándar.
"""
import hashlib
import hmac
import json
import os
import struct
import time

from common import tabla, titulo

SECRETO = os.urandom(24)  # lo conocen el emisor y el servidor, no el atacante


# --------------------------------------------------------------------------
# SHA-256 mínimo en Python. Hace falta para el ataque: hashlib no permite
# arrancar desde un estado interno arbitrario, y el ataque consiste en eso.
# --------------------------------------------------------------------------
K = [
    0x428A2F98, 0x71374491, 0xB5C0FBCF, 0xE9B5DBA5, 0x3956C25B, 0x59F111F1, 0x923F82A4, 0xAB1C5ED5,
    0xD807AA98, 0x12835B01, 0x243185BE, 0x550C7DC3, 0x72BE5D74, 0x80DEB1FE, 0x9BDC06A7, 0xC19BF174,
    0xE49B69C1, 0xEFBE4786, 0x0FC19DC6, 0x240CA1CC, 0x2DE92C6F, 0x4A7484AA, 0x5CB0A9DC, 0x76F988DA,
    0x983E5152, 0xA831C66D, 0xB00327C8, 0xBF597FC7, 0xC6E00BF3, 0xD5A79147, 0x06CA6351, 0x14292967,
    0x27B70A85, 0x2E1B2138, 0x4D2C6DFC, 0x53380D13, 0x650A7354, 0x766A0ABB, 0x81C2C92E, 0x92722C85,
    0xA2BFE8A1, 0xA81A664B, 0xC24B8B70, 0xC76C51A3, 0xD192E819, 0xD6990624, 0xF40E3585, 0x106AA070,
    0x19A4C116, 0x1E376C08, 0x2748774C, 0x34B0BCB5, 0x391C0CB3, 0x4ED8AA4A, 0x5B9CCA4F, 0x682E6FF3,
    0x748F82EE, 0x78A5636F, 0x84C87814, 0x8CC70208, 0x90BEFFFA, 0xA4506CEB, 0xBEF9A3F7, 0xC67178F2,
]
M32 = 0xFFFFFFFF


def _rotr(x: int, n: int) -> int:
    return ((x >> n) | (x << (32 - n))) & M32


def _comprimir(estado: list[int], bloque: bytes) -> list[int]:
    w = list(struct.unpack(">16I", bloque))
    for i in range(16, 64):
        s0 = _rotr(w[i - 15], 7) ^ _rotr(w[i - 15], 18) ^ (w[i - 15] >> 3)
        s1 = _rotr(w[i - 2], 17) ^ _rotr(w[i - 2], 19) ^ (w[i - 2] >> 10)
        w.append((w[i - 16] + s0 + w[i - 7] + s1) & M32)
    a, b, c, d, e, f, g, h = estado
    for i in range(64):
        t1 = (h + (_rotr(e, 6) ^ _rotr(e, 11) ^ _rotr(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i]) & M32
        t2 = ((_rotr(a, 2) ^ _rotr(a, 13) ^ _rotr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) & M32
        a, b, c, d, e, f, g, h = (t1 + t2) & M32, a, b, c, (d + t1) & M32, e, f, g
    return [(x + y) & M32 for x, y in zip(estado, [a, b, c, d, e, f, g, h])]


def relleno_sha256(longitud: int) -> bytes:
    """Relleno que SHA-256 añade a un mensaje de `longitud` bytes."""
    return b"\x80" + b"\x00" * ((55 - longitud) % 64) + struct.pack(">Q", longitud * 8)


def sha256_desde_estado(estado: list[int], datos: bytes, bytes_previos: int) -> str:
    """Continúa un SHA-256 a partir de un estado interno ya conocido."""
    datos += relleno_sha256(bytes_previos + len(datos))
    for i in range(0, len(datos), 64):
        estado = _comprimir(estado, datos[i : i + 64])
    return struct.pack(">8I", *estado).hex()


# --------------------------------------------------------------------------
def demo_hash_no_autentica() -> None:
    titulo("1. Un hash solo detecta errores, no atacantes")
    mensaje = b"pagar=100&destino=alice"
    print(f"Emisor envía : {mensaje.decode()}  sha256={hashlib.sha256(mensaje).hexdigest()[:24]}...")
    falso = b"pagar=9999&destino=mallory"
    print(f"Atacante pone: {falso.decode()}  sha256={hashlib.sha256(falso).hexdigest()[:24]}...")
    print(
        "\nEl receptor recalcula el hash y coincide: cualquiera puede calcular SHA-256.\n"
        "Para autenticar hace falta mezclar un secreto que el atacante no tenga."
    )


def mac_ingenuo(mensaje: bytes) -> str:
    return hashlib.sha256(SECRETO + mensaje).hexdigest()


def demo_extension_de_longitud() -> None:
    titulo("2. El intento ingenuo sha256(secreto + mensaje) y la extensión de longitud")
    mensaje = b"pagar=100&destino=alice"
    firma = mac_ingenuo(mensaje)
    print(f"Mensaje legítimo: {mensaje.decode()}")
    print(f"Firma ingenua   : {firma}\n")
    print(
        "El digest de SHA-256 ES su estado interno al terminar. Quien ve la firma puede\n"
        "seguir calculando desde ahí y añadir datos, sin conocer el secreto.\n"
        "Solo necesita la longitud del secreto, y esa se prueba por fuerza bruta:\n"
    )
    extra = b"&destino=mallory&pagar=9999"
    estado = list(struct.unpack(">8I", bytes.fromhex(firma)))
    for largo_secreto in range(1, 65):
        original = largo_secreto + len(mensaje)
        pegamento = relleno_sha256(original)
        falso = mensaje + pegamento + extra
        firma_falsa = sha256_desde_estado(estado, extra, original + len(pegamento))
        # El servidor verifica con su secreto. El atacante solo ve si acepta o no.
        if hmac.compare_digest(mac_ingenuo(falso), firma_falsa):
            print(f"  Longitud del secreto adivinada: {largo_secreto} bytes (intento {largo_secreto})")
            print(f"  Mensaje falsificado: {falso!r}")
            print(f"  Firma falsificada  : {firma_falsa}")
            print("  El servidor la ACEPTA. El atacante nunca conoció el secreto.")
            break
    print(
        "\nAfecta a MD5, SHA-1, SHA-256 y SHA-512 (construcción Merkle-Damgård).\n"
        "No afecta a SHA-3, BLAKE2 ni a las variantes truncadas como SHA-512/256."
    )


def demo_hmac() -> None:
    titulo("3. HMAC: la forma correcta")
    mensaje = b"pagar=100&destino=alice"
    firma = hmac.new(SECRETO, mensaje, hashlib.sha256).hexdigest()
    print("HMAC(K, m) = H((K xor opad) + H((K xor ipad) + m))   (RFC 2104)\n")
    print(f"Mensaje: {mensaje.decode()}")
    print(f"HMAC-SHA256: {firma}\n")

    def verificar(m: bytes, f: str) -> bool:
        return hmac.compare_digest(hmac.new(SECRETO, m, hashlib.sha256).hexdigest(), f)

    extra = b"&destino=mallory&pagar=9999"
    estado = list(struct.unpack(">8I", bytes.fromhex(firma)))
    extendido_ok = False
    for largo in range(1, 129):
        original = largo + len(mensaje)
        pegamento = relleno_sha256(original)
        firma_falsa = sha256_desde_estado(estado, extra, original + len(pegamento))
        extendido_ok |= verificar(mensaje + pegamento + extra, firma_falsa)
    tabla(
        ["Caso", "¿Aceptado?"],
        [
            ["Mensaje y firma originales", verificar(mensaje, firma)],
            ["Mensaje modificado, firma original", verificar(b"pagar=900&destino=alice", firma)],
            ["Firma calculada con otro secreto", verificar(mensaje, hmac.new(b"otro", mensaje, hashlib.sha256).hexdigest())],
            ["Extensión de longitud (128 longitudes probadas)", extendido_ok],
        ],
    )
    print(
        "\nEl hash exterior oculta el estado interno, así que no hay desde dónde continuar.\n"
        "Por lo mismo HMAC-MD5 y HMAC-SHA1 no están rotos por las colisiones de MD5 y SHA-1,\n"
        "aunque para código nuevo se usa HMAC-SHA256."
    )


def comparar_ingenuo(a: bytes, b: bytes) -> bool:
    """Lo que hace `==` por dentro (memcmp), escrito en Python para que se pueda medir."""
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if x != y:
            return False  # sale en el primer byte distinto: aquí está la fuga
    return True


def demo_comparacion_constante() -> None:
    titulo("4. Comparar firmas en tiempo constante")
    real = hmac.new(SECRETO, b"mensaje", hashlib.sha256).digest()
    print(
        "Una comparación normal se detiene en el primer byte distinto, así que tarda más\n"
        "cuantos más bytes iniciales acierte el atacante. Midiendo tiempos de respuesta\n"
        "puede adivinar la firma byte a byte. `hmac.compare_digest` recorre siempre todo.\n"
    )
    repeticiones = 200_000
    aciertos = (0, 8, 16, 31)
    filas = []
    for nombre, comparar in [("byte a byte con salida temprana", comparar_ingenuo), ("hmac.compare_digest", hmac.compare_digest)]:
        fila = [nombre]
        for n in aciertos:
            intento = real[:n] + bytes(b ^ 0xFF for b in real[n:])
            mejor = float("inf")
            for _ in range(5):
                inicio = time.perf_counter()
                for _ in range(repeticiones):
                    comparar(real, intento)
                mejor = min(mejor, (time.perf_counter() - inicio) / repeticiones * 1e9)
            fila.append(f"{mejor:.0f} ns")
        filas.append(fila)
    tabla(["Comparación"] + [f"{n} bytes correctos" for n in aciertos], filas)
    print(
        "\nLa primera fila crece con cada byte acertado; la segunda no depende del contenido.\n"
        "En C la diferencia es de nanosegundos, pero con muchas muestras se ha explotado en la práctica."
    )


def demo_webhook() -> None:
    titulo("5. Caso real: firmar un webhook y evitar la repetición (replay)")
    tolerancia = 300  # segundos

    def firmar(cuerpo: bytes, ts: int) -> str:
        return hmac.new(SECRETO, f"{ts}.".encode() + cuerpo, hashlib.sha256).hexdigest()

    def recibir(cuerpo: bytes, cabecera: str, ahora: int) -> str:
        campos = dict(par.split("=", 1) for par in cabecera.split(","))
        ts = int(campos["t"])
        if not hmac.compare_digest(firmar(cuerpo, ts), campos["v1"]):
            return "401 firma inválida"
        if abs(ahora - ts) > tolerancia:
            return "401 fuera de la ventana de tiempo (posible replay)"
        return "200 OK"

    ahora = int(time.time())
    cuerpo = json.dumps({"evento": "pago.confirmado", "monto": 100}).encode()
    cabecera = f"t={ahora},v1={firmar(cuerpo, ahora)}"
    print(f"Cuerpo  : {cuerpo.decode()}")
    print(f"X-Firma : {cabecera}\n")
    tabla(
        ["Caso", "Respuesta"],
        [
            ["Webhook legítimo", recibir(cuerpo, cabecera, ahora)],
            ["Cuerpo alterado (monto 9999)", recibir(cuerpo.replace(b"100", b"9999"), cabecera, ahora)],
            ["Timestamp alterado para parecer reciente", recibir(cuerpo, f"t={ahora + 3600},v1={cabecera.split('v1=')[1]}", ahora + 3600)],
            ["Mismo webhook reenviado una hora después", recibir(cuerpo, cabecera, ahora + 3600)],
        ],
    )
    print(
        "\nEl timestamp va DENTRO de lo firmado. Es el esquema de los webhooks de Stripe.\n"
        "GitHub firma solo el cuerpo (cabecera X-Hub-Signature-256), y la firma HS256 de un\n"
        "JWT es este mismo HMAC-SHA256 (ver ../jwt)."
    )


def demo_alternativas() -> None:
    titulo("6. Otros hashes con llave y para qué sirve cada cosa")
    mensaje = b"pagar=100&destino=alice"
    llave = SECRETO
    filas = [
        ["HMAC-SHA256", hmac.new(llave, mensaje, hashlib.sha256).hexdigest()[:32], "El estándar. Sirve con cualquier hash."],
        ["HMAC-SHA3-256", hmac.new(llave, mensaje, hashlib.sha3_256).hexdigest()[:32], "Válido, aunque SHA-3 no necesita HMAC."],
        ["BLAKE2b con llave", hashlib.blake2b(mensaje, key=llave, digest_size=32).hexdigest()[:32], "MAC nativo, más rápido que HMAC."],
        ["SHA3-256(llave + m)", hashlib.sha3_256(llave + mensaje).hexdigest()[:32], "Seguro en SHA-3 (esponja). KMAC es la versión estándar."],
    ]
    tabla(["Construcción", "Tag (primeros 32 hex)", "Nota"], filas)
    print()
    tabla(
        ["Necesito...", "Usar", "No usar"],
        [
            ["Verificar integridad de un archivo", "SHA-256, BLAKE2", "MD5, SHA-1"],
            ["Autenticar un mensaje con secreto compartido", "HMAC-SHA256, BLAKE2 con llave", "hash(secreto + mensaje)"],
            ["Guardar contraseñas", "Argon2id, scrypt, bcrypt", "MD5, SHA-256, HMAC a secas"],
            ["Derivar llaves de un secreto fuerte", "HKDF", "Argon2 (innecesario)"],
            ["Que un tercero verifique sin poder firmar", "Firma digital (RSA, Ed25519)", "HMAC (quien verifica puede firmar)"],
        ],
    )


if __name__ == "__main__":
    demo_hash_no_autentica()
    demo_extension_de_longitud()
    demo_hmac()
    demo_comparacion_constante()
    demo_webhook()
    demo_alternativas()
