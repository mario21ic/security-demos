#!/usr/bin/env python3
"""Hash de contraseñas: MD5 frente a PBKDF2, bcrypt, scrypt y Argon2id.

Simula una base de datos de usuarios filtrada y la ataca con un diccionario,
primero guardada con MD5 y después con funciones diseñadas para contraseñas.
"""
import hashlib
import os
import time

import bcrypt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from common import duracion, tabla, titulo

USUARIOS = {
    "alice": "123456",
    "bob": "dragon2024",
    "carol": "123456",
    "dave": "Peru2025!",
    "erin": "caballo-correcto-bateria-grapa-91",
}

# Diccionario del atacante: palabras comunes combinadas con sufijos típicos.
PALABRAS = [
    "123456", "password", "qwerty", "dragon", "admin", "letmein", "futbol",
    "peru", "Peru", "lima", "Lima", "amor", "secreto", "welcome", "monkey",
]
SUFIJOS = [""] + [str(n) for n in range(100)] + [str(a) for a in range(1990, 2027)]
SIMBOLOS = ["", "!", ".", "*"]
DICCIONARIO = [p + s + x for p in PALABRAS for s in SUFIJOS for x in SIMBOLOS]

# Tamaño de rockyou.txt, la lista de contraseñas filtradas más usada.
ROCKYOU = 14_344_391


def md5_hex(datos: bytes) -> str:
    return hashlib.md5(datos).hexdigest()


def demo_md5_sin_sal() -> float:
    titulo("1. MD5 sin sal: así NO se guardan contraseñas")
    base = {u: md5_hex(p.encode()) for u, p in USUARIOS.items()}
    tabla(["Usuario", "MD5 guardado"], [[u, h] for u, h in base.items()])
    print(
        "\nalice y carol tienen el mismo hash: usan la misma contraseña y se nota.\n"
        "Además, esos hashes ya están en tablas precalculadas (rainbow tables).\n"
    )

    print(f"Ataque de diccionario con {len(DICCIONARIO):,} candidatas contra toda la tabla:")
    por_hash: dict[str, list[str]] = {}
    for u, h in base.items():
        por_hash.setdefault(h, []).append(u)
    inicio = time.perf_counter()
    rotas = {}
    for candidata in DICCIONARIO:
        h = md5_hex(candidata.encode())
        if h in por_hash:
            for u in por_hash[h]:
                rotas[u] = candidata
    seg = time.perf_counter() - inicio
    tabla(
        ["Usuario", "Resultado"],
        [[u, f"ROTA: {rotas[u]!r}" if u in rotas else "resiste (no está en el diccionario)"] for u in USUARIOS],
    )
    tasa = len(DICCIONARIO) / seg
    print(
        f"\nTiempo total: {duracion(seg)} ({tasa:,.0f} hashes/s en Python, 1 núcleo).\n"
        "Un solo cálculo por candidata sirvió para atacar a TODOS los usuarios a la vez."
    )
    return tasa


def demo_md5_con_sal() -> None:
    titulo("2. MD5 con sal: mejora, pero sigue siendo demasiado rápido")
    filas = []
    base = {}
    for u, p in USUARIOS.items():
        sal = os.urandom(16)
        base[u] = (sal, md5_hex(sal + p.encode()))
        filas.append([u, sal.hex()[:16] + "...", base[u][1]])
    tabla(["Usuario", "Sal (aleatoria por usuario)", "MD5(sal + contraseña)"], filas)
    print(
        "\nAhora alice y carol tienen hashes distintos y las rainbow tables no sirven.\n"
        "Pero el atacante conoce la sal (está en la misma tabla) y repite el diccionario por usuario:"
    )
    inicio = time.perf_counter()
    rotas = {}
    for u, (sal, guardado) in base.items():
        for candidata in DICCIONARIO:
            if md5_hex(sal + candidata.encode()) == guardado:
                rotas[u] = candidata
                break
    seg = time.perf_counter() - inicio
    print(f"\n{len(rotas)} de {len(USUARIOS)} contraseñas rotas en {duracion(seg)}: {rotas}")
    print("La sal evita el ataque masivo. No hace más lento cada intento.")


def medir(funcion, repeticiones: int = 3) -> float:
    """Devuelve los segundos que tarda una llamada (la mejor de varias)."""
    mejor = float("inf")
    for _ in range(repeticiones):
        inicio = time.perf_counter()
        funcion()
        mejor = min(mejor, time.perf_counter() - inicio)
    return mejor


def demo_comparativa(tasa_md5: float) -> None:
    titulo("3. Funciones lentas a propósito: PBKDF2, bcrypt, scrypt y Argon2id")
    clave = b"Peru2025!"
    sal = os.urandom(16)
    ph = PasswordHasher()  # Argon2id, perfil de RFC 9106: 64 MiB, 3 pasadas, 4 hilos
    hash_bcrypt = bcrypt.hashpw(clave, bcrypt.gensalt(rounds=12))

    candidatos = [
        ("MD5", "1 pasada", "no", 1 / tasa_md5),
        (
            "PBKDF2-HMAC-SHA256",
            "600 000 iteraciones",
            "no",
            medir(lambda: hashlib.pbkdf2_hmac("sha256", clave, sal, 600_000)),
        ),
        ("bcrypt", "coste 12", "4 KiB", medir(lambda: bcrypt.checkpw(clave, hash_bcrypt))),
        (
            "scrypt",
            "N=2^17, r=8, p=1",
            "128 MiB",
            medir(lambda: hashlib.scrypt(clave, salt=sal, n=2**17, r=8, p=1, maxmem=2**28, dklen=32)),
        ),
        (
            "Argon2id",
            f"m={ph.memory_cost // 1024} MiB, t={ph.time_cost}, p={ph.parallelism}",
            f"{ph.memory_cost // 1024} MiB",
            medir(lambda: ph.hash(clave)),
        ),
    ]
    filas = []
    for nombre, parametros, memoria, seg in candidatos:
        filas.append(
            [nombre, parametros, memoria, duracion(seg), f"{1 / seg:,.1f}", duracion(seg * ROCKYOU)]
        )
    tabla(
        ["Algoritmo", "Parámetros", "Memoria", "Por intento", "Intentos/s", "Recorrer rockyou (1 usuario)"],
        filas,
    )
    print(
        f"\nrockyou.txt tiene {ROCKYOU:,} contraseñas filtradas. Tiempos medidos en esta máquina,\n"
        "con 1 proceso (Argon2id usa sus 4 hilos, por eso aquí sale más rápido que bcrypt).\n"
        "Para el usuario legítimo, esperar unas décimas de segundo en el login no es problema.\n"
        "Para el atacante, cada candidata cuesta lo mismo, multiplicado por millones.\n"
        "Con GPU la diferencia crece: MD5 llega a miles de millones de intentos por segundo,\n"
        "mientras que scrypt y Argon2id exigen mucha memoria por intento y la GPU ayuda mucho menos."
    )


def demo_argon2_en_la_practica() -> None:
    titulo("4. Argon2id en la práctica: guardar, verificar y migrar")
    ph = PasswordHasher()
    guardado = ph.hash("Peru2025!")
    print("Lo que se guarda en la base de datos (una sola columna):\n")
    print(f"  {guardado}\n")
    partes = guardado.split("$")
    tabla(
        ["Campo", "Valor", "Significado"],
        [
            ["algoritmo", partes[1], "variante de Argon2"],
            ["versión", partes[2], "versión del algoritmo"],
            ["parámetros", partes[3], "memoria (KiB), pasadas, hilos"],
            ["sal", partes[4], "aleatoria, distinta en cada hash"],
            ["hash", partes[5][:22] + "...", "resultado"],
        ],
    )
    print("\nMisma contraseña, dos hashes distintos (la sal va incluida):")
    print(f"  {ph.hash('123456')}\n  {ph.hash('123456')}\n")

    print("Verificación:")
    print(f"  contraseña correcta   -> {ph.verify(guardado, 'Peru2025!')}")
    try:
        ph.verify(guardado, "Peru2024!")
    except VerifyMismatchError:
        print("  contraseña incorrecta -> VerifyMismatchError")

    print("\nSubir el coste con el tiempo sin obligar a cambiar contraseñas:")
    mas_fuerte = PasswordHasher(memory_cost=131072)
    print(f"  ¿el hash antiguo necesita rehash con 128 MiB? {mas_fuerte.check_needs_rehash(guardado)}")
    print("  Se recalcula en el siguiente login correcto, que es cuando se tiene la contraseña en claro.")

    print("\nMigrar una tabla que estaba en MD5, también en el login:")
    tabla_usuarios = {"alice": {"esquema": "md5", "hash": md5_hex(b"123456")}}

    def login(usuario: str, clave: str) -> bool:
        fila = tabla_usuarios[usuario]
        if fila["esquema"] == "md5":
            if md5_hex(clave.encode()) != fila["hash"]:
                return False
            tabla_usuarios[usuario] = {"esquema": "argon2id", "hash": ph.hash(clave)}
            return True
        try:
            return ph.verify(fila["hash"], clave)
        except VerifyMismatchError:
            return False

    print(f"  antes : {tabla_usuarios['alice']}")
    print(f"  login correcto de alice -> {login('alice', '123456')}")
    print(f"  después: esquema={tabla_usuarios['alice']['esquema']}, hash={tabla_usuarios['alice']['hash'][:40]}...")
    print(f"  segundo login, ya con Argon2id -> {login('alice', '123456')}")
    print(
        "\nOjo: Argon2id no salva una contraseña como '123456'. Sube el coste de cada intento,\n"
        "pero las primeras candidatas del diccionario caen igual. Hace falta además limitar\n"
        "intentos de login y rechazar contraseñas que ya aparecen en filtraciones."
    )


if __name__ == "__main__":
    tasa = demo_md5_sin_sal()
    demo_md5_con_sal()
    demo_comparativa(tasa)
    demo_argon2_en_la_practica()
