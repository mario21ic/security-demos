"""App web con login en dos pasos: contraseña + código TOTP.

Escucha en http://127.0.0.1:5010. Todo el estado vive en memoria.
"""
import hashlib
import os
import secrets
import time

from flask import Flask, jsonify, request

import totp

ISSUER = "SecurityDemos"
MFA_TOKEN_TTL_SECONDS = 120   # tiempo para escribir el código tras la contraseña
MAX_FAILED_CODES = 5          # fallos seguidos antes de bloquear el segundo paso
LOCK_SECONDS = int(os.environ.get("LOCK_SECONDS", "60"))
RECOVERY_CODES = 5

app = Flask(__name__)
app.json.ensure_ascii = False   # tildes legibles en las respuestas

# username -> datos del usuario. En producción: base de datos, contraseña con
# Argon2 y secreto TOTP cifrado (el servidor necesita leerlo, no se puede hashear).
USERS = {
    "alice": {"password": "alice123"},
    "bob": {"password": "bob123"},
}
for _user in USERS.values():
    _user.update(
        totp_secret=None,        # secreto activo
        pending_secret=None,     # secreto generado pero aún sin confirmar
        last_step=-1,            # última ventana de tiempo aceptada (anti-reuso)
        recovery_hashes=set(),   # SHA-256 de los códigos de recuperación sin usar
        failed_codes=0,
        locked_until=0.0,
    )

SESSIONS = {}     # token -> username                (sesión completa)
MFA_TOKENS = {}   # token -> (username, expiración)  (solo pasó la contraseña)


def error(status: int, message: str):
    return jsonify(error=message), status


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def bearer_token() -> str | None:
    header = request.headers.get("Authorization", "")
    return header[7:] if header.startswith("Bearer ") else None


def session_user() -> str | None:
    return SESSIONS.get(bearer_token() or "")


def new_session(username: str):
    token = secrets.token_urlsafe(32)
    SESSIONS[token] = username
    return jsonify(access_token=token, username=username)


@app.post("/login")
def login():
    """Paso 1: contraseña. Si el usuario tiene 2FA, todavía NO hay sesión."""
    body = request.get_json(silent=True) or {}
    username = body.get("username", "")
    user = USERS.get(username)
    if not user or not secrets.compare_digest(user["password"], body.get("password", "")):
        return error(401, "usuario o contraseña incorrectos")
    if not user["totp_secret"]:
        return new_session(username)
    mfa_token = secrets.token_urlsafe(32)
    MFA_TOKENS[mfa_token] = (username, time.time() + MFA_TOKEN_TTL_SECONDS)
    return jsonify(mfa_required=True, mfa_token=mfa_token)


@app.post("/login/2fa")
def login_second_factor():
    """Paso 2: código TOTP (o un código de recuperación)."""
    body = request.get_json(silent=True) or {}
    username, expires = MFA_TOKENS.get(body.get("mfa_token", ""), (None, 0))
    if not username or time.time() > expires:
        return error(401, "mfa_token inválido o expirado; vuelve a iniciar sesión")
    user = USERS[username]

    if time.time() < user["locked_until"]:
        wait = int(user["locked_until"] - time.time()) + 1
        return error(429, f"demasiados intentos; segundo factor bloqueado {wait}s")

    if "recovery_code" in body:
        digest = sha256(str(body["recovery_code"]).strip().lower())
        ok = digest in user["recovery_hashes"]
        user["recovery_hashes"].discard(digest)        # cada uno sirve una sola vez
        reason = "código de recuperación inválido o ya usado"
    else:
        step = totp.verify(user["totp_secret"], str(body.get("code", "")))
        if step is None:
            ok, reason = False, "código incorrecto o fuera de la ventana de tiempo"
        elif step <= user["last_step"]:
            ok, reason = False, "código ya utilizado; espera al siguiente"
        else:
            ok, user["last_step"] = True, step

    if not ok:
        user["failed_codes"] += 1
        if user["failed_codes"] >= MAX_FAILED_CODES:
            user["failed_codes"] = 0
            user["locked_until"] = time.time() + LOCK_SECONDS
        return error(401, reason)

    user["failed_codes"] = 0
    del MFA_TOKENS[body["mfa_token"]]
    return new_session(username)


@app.post("/2fa/setup")
def setup():
    """Genera el secreto y la URI del QR. No se activa hasta confirmarlo."""
    username = session_user()
    if not username:
        return error(401, "se requiere una sesión completa")
    user = USERS[username]
    if user["totp_secret"]:
        return error(409, "el segundo factor ya está activo")
    user["pending_secret"] = totp.generate_secret()
    return jsonify(
        secret=user["pending_secret"],
        otpauth_uri=totp.provisioning_uri(user["pending_secret"], username, ISSUER),
    )


@app.post("/2fa/confirm")
def confirm():
    """Activa el 2FA solo si el usuario demuestra que su app genera códigos válidos."""
    username = session_user()
    if not username:
        return error(401, "se requiere una sesión completa")
    user = USERS[username]
    if not user["pending_secret"]:
        return error(400, "primero llama a /2fa/setup")
    code = str((request.get_json(silent=True) or {}).get("code", ""))
    step = totp.verify(user["pending_secret"], code)
    if step is None:
        return error(401, "código incorrecto; el segundo factor sigue desactivado")
    user["totp_secret"], user["pending_secret"] = user["pending_secret"], None
    user["last_step"] = step      # ese código ya no servirá para iniciar sesión
    codes = [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}-{secrets.token_hex(2)}"
             for _ in range(RECOVERY_CODES)]
    user["recovery_hashes"] = {sha256(c) for c in codes}
    # Se muestran una única vez; el servidor solo guarda su hash.
    return jsonify(enabled=True, recovery_codes=codes)


@app.get("/profile")
def profile():
    username = session_user()
    if not username:
        return error(401, "se requiere una sesión completa (contraseña + segundo factor)")
    return jsonify(username=username, two_factor_enabled=bool(USERS[username]["totp_secret"]))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5010)
