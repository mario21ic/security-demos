"""Cliente de la demo: activa el segundo factor y prueba los ataques típicos.

Requiere app.py corriendo en el puerto 5020.

  python3 client.py            recorrido automático (pyotp hace de app del teléfono)
  python3 client.py --manual   muestra el QR para que lo escanees con tu teléfono
"""
import os
import sys
import time

import pyotp
import qrcode
import requests

APP_URL = os.environ.get("APP_URL", "http://127.0.0.1:5020")

failures = 0


def post(path: str, token: str | None = None, **body) -> requests.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return requests.post(f"{APP_URL}{path}", json=body, headers=headers, timeout=5)


def profile(token: str | None) -> requests.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return requests.get(f"{APP_URL}/profile", headers=headers, timeout=5)


def check(title: str, resp: requests.Response, expected: int) -> requests.Response:
    global failures
    ok = resp.status_code == expected
    failures += not ok
    print(f"[{'OK' if ok else 'FALLO'}] {title}")
    print(f"       HTTP {resp.status_code} (esperado {expected}) -> {resp.text.strip()}")
    return resp


def print_qr(uri: str) -> None:
    qr = qrcode.QRCode(border=1)
    qr.add_data(uri)
    qr.print_ascii(invert=True)


def password_step(username: str, password: str) -> str:
    """Paso 1 del login de un usuario con 2FA: devuelve el mfa_token."""
    resp = post("/login", username=username, password=password)
    resp.raise_for_status()
    return resp.json()["mfa_token"]


def enroll(username: str, password: str) -> tuple[pyotp.TOTP, list[str]]:
    """Activa el 2FA. pyotp hace de app autenticadora: solo conoce el secreto."""
    session = post("/login", username=username, password=password).json()["access_token"]
    setup = post("/2fa/setup", session).json()
    phone = pyotp.TOTP(setup["secret"])
    resp = post("/2fa/confirm", session, code=phone.now())
    resp.raise_for_status()
    return phone, resp.json()["recovery_codes"]


def wrong_code(phone: pyotp.TOTP) -> str:
    """Un código que seguro no es válido en la ventana actual."""
    now = time.time()
    valid = {phone.at(now + delta) for delta in (-60, -30, 0, 30, 60)}
    return next(c for c in ("000000", "111111", "222222", "333333", "444444", "555555")
                if c not in valid)


def automatic() -> None:
    print("== 1. Antes de activar el segundo factor ==")
    resp = check("alice entra solo con contraseña", post("/login", username="alice", password="alice123"), 200)
    session = resp.json()["access_token"]
    check("alice lee /profile", profile(session), 200)

    print("\n== 2. Alta del segundo factor ==")
    setup = check("alice pide un secreto TOTP", post("/2fa/setup", session), 200).json()
    print(f"       Secreto (base32): {setup['secret']}")
    print(f"       URI del QR:       {setup['otpauth_uri']}")
    print_qr(setup["otpauth_uri"])
    phone = pyotp.TOTP(setup["secret"])     # el "teléfono" de alice
    check("confirmar con un código incorrecto no activa nada",
          post("/2fa/confirm", session, code=wrong_code(phone)), 401)
    enroll_code = phone.now()
    resp = check("confirmar con el código del teléfono activa el 2FA",
                 post("/2fa/confirm", session, code=enroll_code), 200)
    recovery_codes = resp.json()["recovery_codes"]

    print("\n== 3. Un atacante que robó la contraseña de alice ==")
    resp = check("la contraseña sola ya no da sesión, solo un mfa_token",
                 post("/login", username="alice", password="alice123"), 200)
    mfa_token = resp.json()["mfa_token"]
    check("el mfa_token no sirve como sesión", profile(mfa_token), 401)
    check("código inventado", post("/login/2fa", mfa_token=mfa_token, code=wrong_code(phone)), 401)
    check("código viejo de hace 5 minutos (capturado por phishing)",
          post("/login/2fa", mfa_token=mfa_token, code=phone.at(time.time() - 300)), 401)
    check("reutilizar el código con el que se activó el 2FA",
          post("/login/2fa", mfa_token=mfa_token, code=enroll_code), 401)

    print("\n== 4. Alice, con su teléfono ==")
    next_code = phone.at(time.time() + 30)   # reloj del teléfono 30 s adelantado
    resp = check("código válido (reloj del teléfono adelantado 30 s)",
                 post("/login/2fa", mfa_token=mfa_token, code=next_code), 200)
    check("alice lee /profile con la sesión completa", profile(resp.json()["access_token"]), 200)
    mfa_token = password_step("alice", "alice123")
    check("ese mismo código no sirve una segunda vez",
          post("/login/2fa", mfa_token=mfa_token, code=next_code), 401)

    print("\n== 5. Alice pierde el teléfono ==")
    check("entra con un código de recuperación",
          post("/login/2fa", mfa_token=mfa_token, recovery_code=recovery_codes[0]), 200)
    mfa_token = password_step("alice", "alice123")
    check("el código de recuperación es de un solo uso",
          post("/login/2fa", mfa_token=mfa_token, recovery_code=recovery_codes[0]), 401)

    print("\n== 6. Fuerza bruta sobre el segundo factor de bob ==")
    bob_phone, _ = enroll("bob", "bob123")
    mfa_token = password_step("bob", "bob123")
    bad = wrong_code(bob_phone)
    for attempt in range(1, 6):
        check(f"intento {attempt} con código incorrecto",
              post("/login/2fa", mfa_token=mfa_token, code=bad), 401)
    check("sexto intento: bloqueado", post("/login/2fa", mfa_token=mfa_token, code=bad), 429)
    check("durante el bloqueo ni el código correcto entra",
          post("/login/2fa", mfa_token=mfa_token, code=bob_phone.at(time.time() + 30)), 429)

    print()
    if failures:
        print(f"{failures} caso(s) no dieron el resultado esperado.")
        sys.exit(1)
    print("Todos los casos dieron el resultado esperado.")


def manual() -> None:
    """Alta e inicio de sesión con una app autenticadora real."""
    session = post("/login", username="alice", password="alice123").json()
    if "access_token" not in session:
        sys.exit("alice ya tiene 2FA activo. Reinicia app.py para empezar de cero.")
    setup = post("/2fa/setup", session["access_token"]).json()
    print("Escanea este QR con Google Authenticator, Aegis, 1Password, etc.")
    print_qr(setup["otpauth_uri"])
    print(f"O escribe el secreto a mano: {setup['secret']}\n")
    while True:
        resp = post("/2fa/confirm", session["access_token"], code=input("Código de la app: "))
        print(f"HTTP {resp.status_code} -> {resp.text.strip()}")
        if resp.ok:
            break
    print("\n2FA activo. Guarda los códigos de recuperación. Ahora inicia sesión de nuevo.")
    mfa_token = password_step("alice", "alice123")
    print("Contraseña correcta. Espera a que la app muestre un código NUEVO.")
    while True:
        resp = post("/login/2fa", mfa_token=mfa_token, code=input("Código de la app: "))
        print(f"HTTP {resp.status_code} -> {resp.text.strip()}")
        if resp.ok or resp.status_code == 429:
            break


if __name__ == "__main__":
    manual() if "--manual" in sys.argv else automatic()
