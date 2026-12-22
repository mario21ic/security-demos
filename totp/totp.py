"""TOTP (RFC 6238) escrito a mano sobre HOTP (RFC 4226), solo con la librería estándar.

Es lo que hace por dentro Google Authenticator, Aegis, 1Password, etc.
Ejecuta `python3 totp.py` para comprobarlo contra los vectores de prueba del RFC.
"""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote, urlencode

DIGITS = 6      # largo del código
PERIOD = 30     # segundos que dura cada código


def generate_secret(num_bytes: int = 20) -> str:
    """Secreto aleatorio de 160 bits en base32 (el formato que esperan las apps)."""
    return base64.b32encode(secrets.token_bytes(num_bytes)).decode().rstrip("=")


def _decode_secret(secret_b32: str) -> bytes:
    cleaned = secret_b32.replace(" ", "").upper()
    return base64.b32decode(cleaned + "=" * (-len(cleaned) % 8))


def hotp(key: bytes, counter: int, digits: int = DIGITS, digest=hashlib.sha1) -> str:
    """HOTP: HMAC del contador, truncado a `digits` dígitos decimales."""
    mac = hmac.new(key, struct.pack(">Q", counter), digest).digest()
    offset = mac[-1] & 0x0F                                  # truncado dinámico
    number = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**digits).zfill(digits)


def time_step(at: float | None = None, period: int = PERIOD) -> int:
    """Número de ventana de 30 s desde 1970. Es el 'contador' de TOTP."""
    return int((time.time() if at is None else at) // period)


def totp(secret_b32: str, at: float | None = None) -> str:
    """TOTP = HOTP usando la hora como contador."""
    return hotp(_decode_secret(secret_b32), time_step(at))


def verify(secret_b32: str, code: str, window: int = 1, at: float | None = None) -> int | None:
    """Devuelve la ventana de tiempo a la que pertenece `code`, o None si no es válido.

    `window=1` acepta también el código anterior y el siguiente, para tolerar
    relojes desfasados hasta 30 s. Devolver la ventana permite al servidor
    recordar la última usada y rechazar la reutilización del mismo código.
    """
    code = code.replace(" ", "")
    if len(code) != DIGITS or not code.isdigit():
        return None
    key = _decode_secret(secret_b32)
    current = time_step(at)
    matched = None
    for step in range(current - window, current + window + 1):
        # compare_digest compara en tiempo constante; no se corta al primer acierto.
        if hmac.compare_digest(hotp(key, step), code):
            matched = step
    return matched


def provisioning_uri(secret_b32: str, account: str, issuer: str) -> str:
    """URI otpauth:// que se codifica en el QR que escanea la app."""
    label = quote(f"{issuer}:{account}")
    params = urlencode({
        "secret": secret_b32, "issuer": issuer,
        "algorithm": "SHA1", "digits": DIGITS, "period": PERIOD,
    })
    return f"otpauth://totp/{label}?{params}"


def _self_test() -> None:
    # Vectores del apéndice B del RFC 6238 (SHA-1, 8 dígitos, secreto ASCII).
    key = b"12345678901234567890"
    vectors = {
        59: "94287082", 1111111109: "07081804", 1111111111: "14050471",
        1234567890: "89005924", 2000000000: "69279037", 20000000000: "65353130",
    }
    for at, expected in vectors.items():
        got = hotp(key, time_step(at), digits=8)
        status = "OK" if got == expected else "FALLO"
        print(f"[{status}] t={at:<12} esperado={expected} obtenido={got}")
        assert got == expected
    print("La implementación coincide con los vectores del RFC 6238.")


if __name__ == "__main__":
    _self_test()
