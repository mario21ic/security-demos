"""Relying party (servidor) de la demo de passkeys con WebAuthn.

Guarda todo en memoria: al reiniciar se pierden usuarios y passkeys.
"""
import os
import secrets

from flask import Flask, jsonify, request, send_from_directory, session
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

PORT = int(os.environ.get("PORT", "8000"))
# El RP ID es el dominio al que queda atada cada passkey. El origen es lo que
# el navegador escribe en clientDataJSON y el servidor compara al verificar.
RP_ID = os.environ.get("RP_ID", "localhost")
RP_NAME = "Demo de passkeys"
ORIGIN = os.environ.get("ORIGIN", f"http://localhost:{PORT}")

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

# username -> {"id": bytes, "credentials": [credential_id (bytes), ...]}
USERS = {}
# credential_id (bytes) -> {"username", "public_key", "sign_count", ...}
CREDENTIALS = {}


def error(message, status=400):
    return jsonify({"ok": False, "error": message}), status


def options_response(options):
    return app.response_class(options_to_json(options), mimetype="application/json")


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.post("/register/options")
def register_options():
    username = (request.get_json(silent=True) or {}).get("username", "").strip().lower()
    if not username or len(username) > 64:
        return error("Falta el nombre de usuario")

    user = USERS.get(username)
    # Añadir una passkey a una cuenta que ya existe solo se permite con la
    # sesión iniciada. Sin esta comprobación cualquiera podría registrar su
    # propia passkey sobre la cuenta de otra persona.
    if user and session.get("username") != username:
        return error("Ese usuario ya existe. Inicia sesión para añadir otra passkey.", 409)

    user_id = user["id"] if user else secrets.token_bytes(16)
    options = generate_registration_options(
        rp_id=RP_ID,
        rp_name=RP_NAME,
        user_name=username,
        user_id=user_id,
        user_display_name=username,
        authenticator_selection=AuthenticatorSelectionCriteria(
            # "required" crea una credencial descubrible: el autenticador
            # guarda el usuario y permite iniciar sesión sin escribirlo.
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.PREFERRED,
        ),
        # Evita registrar dos veces el mismo autenticador en la misma cuenta.
        exclude_credentials=[
            PublicKeyCredentialDescriptor(id=cid) for cid in (user["credentials"] if user else [])
        ],
    )
    session["registration"] = {
        "challenge": bytes_to_base64url(options.challenge),
        "username": username,
        "user_id": bytes_to_base64url(user_id),
    }
    return options_response(options)


@app.post("/register/verify")
def register_verify():
    # pop: el challenge es de un solo uso, valga o no la respuesta.
    pending = session.pop("registration", None)
    if not pending:
        return error("No hay un registro en curso")
    try:
        verified = verify_registration_response(
            credential=request.get_data(as_text=True),
            expected_challenge=base64url_to_bytes(pending["challenge"]),
            expected_rp_id=RP_ID,
            expected_origin=ORIGIN,
        )
    except (WebAuthnException, ValueError, KeyError, TypeError) as exc:
        return error(f"Registro rechazado: {exc}")

    if verified.credential_id in CREDENTIALS:
        return error("Esa credencial ya está registrada")

    username = pending["username"]
    user = USERS.setdefault(
        username, {"id": base64url_to_bytes(pending["user_id"]), "credentials": []}
    )
    user["credentials"].append(verified.credential_id)
    CREDENTIALS[verified.credential_id] = {
        "username": username,
        "public_key": verified.credential_public_key,
        "sign_count": verified.sign_count,
        "aaguid": verified.aaguid,
        "device_type": verified.credential_device_type.value,
        "backed_up": verified.credential_backed_up,
    }
    session["username"] = username
    return jsonify({"ok": True, "username": username})


@app.post("/login/options")
def login_options():
    username = (request.get_json(silent=True) or {}).get("username", "").strip().lower()
    allow = None
    if username:
        # Con usuario: se indican sus credenciales (sirve para llaves no
        # descubribles). Si el usuario no existe la lista va vacía, igual que
        # en el flujo sin usuario, para no revelar qué cuentas existen.
        user = USERS.get(username)
        allow = [PublicKeyCredentialDescriptor(id=cid) for cid in user["credentials"]] if user else None
    options = generate_authentication_options(
        rp_id=RP_ID,
        allow_credentials=allow,
        user_verification=UserVerificationRequirement.PREFERRED,
    )
    session["authentication"] = {"challenge": bytes_to_base64url(options.challenge)}
    return options_response(options)


@app.post("/login/verify")
def login_verify():
    pending = session.pop("authentication", None)
    if not pending:
        return error("No hay un inicio de sesión en curso")
    body = request.get_json(silent=True) or {}
    try:
        credential_id = base64url_to_bytes(body.get("rawId", ""))
    except Exception:
        return error("Respuesta mal formada")
    stored = CREDENTIALS.get(credential_id)
    if not stored:
        return error("Passkey desconocida", 401)
    try:
        verified = verify_authentication_response(
            credential=body,
            expected_challenge=base64url_to_bytes(pending["challenge"]),
            expected_rp_id=RP_ID,
            expected_origin=ORIGIN,
            credential_public_key=stored["public_key"],
            credential_current_sign_count=stored["sign_count"],
        )
    except (WebAuthnException, ValueError, KeyError, TypeError) as exc:
        return error(f"Inicio de sesión rechazado: {exc}", 401)

    stored["sign_count"] = verified.new_sign_count
    session["username"] = stored["username"]
    return jsonify({"ok": True, "username": stored["username"]})


@app.get("/me")
def me():
    username = session.get("username")
    if not username or username not in USERS:
        return error("No has iniciado sesión", 401)
    return jsonify(
        {
            "ok": True,
            "username": username,
            "passkeys": [
                {
                    "credential_id": bytes_to_base64url(cid),
                    "sign_count": CREDENTIALS[cid]["sign_count"],
                    "device_type": CREDENTIALS[cid]["device_type"],
                    "backed_up": CREDENTIALS[cid]["backed_up"],
                }
                for cid in USERS[username]["credentials"]
            ],
        }
    )


@app.post("/logout")
def logout():
    session.clear()
    return jsonify({"ok": True})


@app.get("/debug/db")
def debug_db():
    """Lo que vería quien robase la base de datos: solo claves públicas."""
    return jsonify(
        {
            username: [
                {
                    "credential_id": bytes_to_base64url(cid),
                    "public_key_cose": CREDENTIALS[cid]["public_key"].hex(),
                    "sign_count": CREDENTIALS[cid]["sign_count"],
                    "aaguid": CREDENTIALS[cid]["aaguid"],
                }
                for cid in user["credentials"]
            ]
            for username, user in USERS.items()
        }
    )


if __name__ == "__main__":
    print(f"RP ID: {RP_ID}  origen esperado: {ORIGIN}")
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=PORT)
