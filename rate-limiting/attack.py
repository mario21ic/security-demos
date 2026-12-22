"""Ataque de diccionario contra los tres logins de app.py.

Requiere app.py corriendo (puerto 5010). Úsalo solo contra esta demo.
"""
import os
import sys
import time
from collections import Counter

import requests

BASE_URL = os.environ.get("BASE_URL", "http://127.0.0.1:5010")
TARGET_USER = "alice"
REAL_PASSWORD = "sunshine42"

# Diccionario pequeño de contraseñas comunes. La correcta está en el puesto 25.
WORDLIST = [
    "123456", "password", "12345678", "qwerty", "abc123",
    "111111", "letmein", "monkey", "dragon", "iloveyou",
    "admin", "welcome", "football", "princess", "master",
    "hello123", "freedom", "whatever", "trustno1", "batman",
    "shadow", "superman", "michael", "alice123", "sunshine42",
    "passw0rd", "starwars", "qazwsx", "654321", "zaq12wsx",
]

failures = 0


def try_login(version: str, password: str, headers: dict | None = None) -> requests.Response:
    return requests.post(
        f"{BASE_URL}/{version}/login",
        json={"username": TARGET_USER, "password": password},
        headers=headers or {},
        timeout=5,
    )


def attack(version: str, spoof_ip: bool = False) -> tuple[str | None, Counter, list[str]]:
    """Prueba todo el diccionario. Devuelve la contraseña hallada, el conteo
    de respuestas por código y los motivos de los 429 en orden de aparición."""
    statuses: Counter = Counter()
    reasons: list[str] = []
    found = None
    for i, password in enumerate(WORDLIST, start=1):
        # Con spoof_ip, cada petición dice venir de una IP distinta.
        headers = {"X-Forwarded-For": f"203.0.113.{i}"} if spoof_ip else None
        resp = try_login(version, password, headers)
        statuses[resp.status_code] += 1
        if resp.status_code == 429:
            reason = resp.json().get("reason", "?")
            if reason not in reasons:
                reasons.append(reason)
        if resp.status_code == 200:
            found = password
            break
    return found, statuses, reasons


def report(title: str, version: str, spoof_ip: bool, expect_found: bool) -> None:
    global failures
    print(f"\n== {title}")
    start = time.monotonic()
    found, statuses, reasons = attack(version, spoof_ip)
    elapsed = time.monotonic() - start

    total = sum(statuses.values())
    detail = ", ".join(f"{count} x {code}" for code, count in sorted(statuses.items()))
    print(f"   Intentos: {total} en {elapsed:.2f} s ({detail})")
    if reasons:
        print(f"   Bloqueado por: {', '.join(reasons)}")
    if found:
        print(f"   Contraseña encontrada: {found!r}")
    else:
        print("   Contraseña NO encontrada")

    if bool(found) == expect_found:
        print("   [OK] resultado esperado")
    else:
        print("   [FALLO] resultado inesperado")
        failures += 1


def legit_login_after_wait() -> None:
    """La dueña de la cuenta espera lo que indica Retry-After y entra."""
    global failures
    print("\n== 5. /v3: alice, con su contraseña real, después del ataque")
    for _ in range(4):
        resp = try_login("v3", REAL_PASSWORD)
        if resp.status_code != 429:
            break
        wait = int(resp.headers["Retry-After"])
        print(f"   429 por {resp.json()['reason']}: Retry-After {wait} s, esperando...")
        time.sleep(wait + 0.2)
    print(f"   Respuesta final: {resp.status_code} {resp.json()}")
    if resp.status_code == 200:
        print("   [OK] el bloqueo es temporal, la usuaria legítima recupera el acceso")
    else:
        print("   [FALLO] la usuaria legítima no pudo entrar")
        failures += 1


def main() -> int:
    try:
        requests.get(f"{BASE_URL}/health", timeout=2).raise_for_status()
    except requests.RequestException:
        print(f"No hay respuesta en {BASE_URL}. Arranca antes app.py.", file=sys.stderr)
        return 2

    print(f"Objetivo: usuario {TARGET_USER!r}, diccionario de {len(WORDLIST)} contraseñas")

    report("1. /v1 sin límite", "v1", spoof_ip=False, expect_found=True)
    report("2. /v2 límite por IP, ataque directo", "v2", spoof_ip=False, expect_found=False)
    report("3. /v2 límite por IP, rotando X-Forwarded-For", "v2", spoof_ip=True, expect_found=True)
    report("4. /v3 IP real + bloqueo por cuenta, rotando X-Forwarded-For", "v3",
           spoof_ip=True, expect_found=False)
    legit_login_after_wait()

    print()
    if failures:
        print(f"{failures} caso(s) con resultado inesperado")
        return 1
    print("Todos los casos dieron el resultado esperado")
    return 0


if __name__ == "__main__":
    sys.exit(main())
