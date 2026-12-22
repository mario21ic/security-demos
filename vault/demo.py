"""Demo de credenciales dinámicas: una app pide a Vault usuarios temporales de PostgreSQL.

Requiere el entorno de docker-compose.yml levantado (Vault en 8200, PostgreSQL en 5432).
La app nunca conoce una contraseña fija de la base de datos: solo sabe
autenticarse contra Vault.
"""
import os
import sys
import time

import hvac
import psycopg

VAULT_ADDR = os.environ.get("VAULT_ADDR", "http://127.0.0.1:8200")
APP_ROLE_ID = os.environ.get("APP_ROLE_ID", "demo-app")
APP_SECRET_ID = os.environ.get("APP_SECRET_ID", "demo-app-secret-id")
PG_HOST = os.environ.get("PG_HOST", "127.0.0.1")
PG_PORT = os.environ.get("PG_PORT", "5432")
PG_DB = os.environ.get("PG_DB", "tienda")

failures = 0


def step(title: str) -> None:
    print(f"\n=== {title} ===")


def check(title: str, ok: bool, detail: str = "") -> None:
    global failures
    failures += not ok
    print(f"[{'OK' if ok else 'FALLO'}] {title}")
    if detail:
        print(f"       {detail}")


def first_line(exc: Exception) -> str:
    text = str(exc).strip()
    return text.splitlines()[0] if text else type(exc).__name__


def connect(creds: dict) -> psycopg.Connection:
    return psycopg.connect(
        host=PG_HOST,
        port=PG_PORT,
        dbname=PG_DB,
        user=creds["username"],
        password=creds["password"],
        connect_timeout=5,
        autocommit=True,
    )


def new_creds(vault: hvac.Client, role: str) -> dict:
    """Pide a Vault un usuario nuevo de PostgreSQL para el rol indicado."""
    resp = vault.secrets.database.generate_credentials(name=role)
    return {
        "username": resp["data"]["username"],
        "password": resp["data"]["password"],
        "lease_id": resp["lease_id"],
        "ttl": resp["lease_duration"],
    }


def dynamic_users(conn: psycopg.Connection) -> list[tuple]:
    """Usuarios creados por Vault que existen ahora mismo en PostgreSQL."""
    return conn.execute(
        "SELECT rolname, rolvaliduntil FROM pg_roles WHERE rolname LIKE 'v-%' ORDER BY rolname"
    ).fetchall()


def main() -> int:
    step("1. La app se autentica en Vault con AppRole")
    vault = hvac.Client(url=VAULT_ADDR)
    try:
        login = vault.auth.approle.login(role_id=APP_ROLE_ID, secret_id=APP_SECRET_ID)
    except (hvac.exceptions.VaultError, OSError) as exc:
        print(f"No se pudo iniciar sesión en Vault ({VAULT_ADDR}): {first_line(exc)}")
        print("¿Está levantado y configurado? Revisa: docker compose logs vault-init")
        return 1
    check(
        "Login correcto: Vault devuelve un token de corta vida",
        vault.is_authenticated(),
        f"políticas={login['auth']['policies']} ttl={login['auth']['lease_duration']}s",
    )

    step("2. Pide credenciales de base de datos")
    creds = new_creds(vault, "readonly")
    print(f"       usuario  : {creds['username']}")
    print(f"       password : {creds['password'][:4]}… (generada por Vault)")
    print(f"       lease_id : {creds['lease_id']}")
    print(f"       ttl      : {creds['ttl']}s")
    check("Vault creó un usuario de PostgreSQL en el momento", creds["username"].startswith("v-"))

    step("3. Usa esas credenciales en PostgreSQL")
    conn = connect(creds)
    rows = conn.execute("SELECT nombre, precio FROM productos ORDER BY id").fetchall()
    check("SELECT permitido", len(rows) > 0, f"{len(rows)} productos, el primero: {rows[0]}")
    try:
        conn.execute("INSERT INTO productos (nombre, precio) VALUES ('intruso', 1)")
        check("INSERT rechazado (el rol es de solo lectura)", False, "el INSERT funcionó")
    except psycopg.errors.InsufficientPrivilege as exc:
        check("INSERT rechazado (el rol es de solo lectura)", True, first_line(exc))

    step("4. Cada petición devuelve un usuario distinto")
    creds2 = new_creds(vault, "readonly")
    check(
        "Segundo usuario, distinto del primero",
        creds2["username"] != creds["username"],
        creds2["username"],
    )
    for name, valid_until in dynamic_users(conn):
        print(f"       en pg_roles: {name}  (válido hasta {valid_until:%H:%M:%S %Z})")

    step("5. La política de Vault limita lo que la app puede pedir")
    try:
        new_creds(vault, "readwrite")
        check("database/creds/readwrite denegado", False, "Vault entregó credenciales de escritura")
    except hvac.exceptions.Forbidden:
        check("database/creds/readwrite denegado", True, "HTTP 403 permission denied")
    try:
        vault.read("database/config/tienda")
        check("database/config/tienda denegado", False, "la app pudo leer la configuración")
    except hvac.exceptions.Forbidden:
        check("database/config/tienda denegado", True, "HTTP 403 permission denied")

    step("6. Renovar el lease alarga la vida, hasta el max_ttl")
    renewed = vault.sys.renew_lease(lease_id=creds["lease_id"], increment=120)
    check(
        "Renovado a 120s",
        110 <= renewed["lease_duration"] <= 120,
        f"ttl={renewed['lease_duration']}s",
    )
    renewed = vault.sys.renew_lease(lease_id=creds["lease_id"], increment=3600)
    check(
        "Pedir 1 hora queda recortado al max_ttl del rol (5 min)",
        renewed["lease_duration"] <= 300,
        f"ttl={renewed['lease_duration']}s",
    )

    step("7. Revocar el lease borra el usuario de inmediato")
    vault.sys.revoke_lease(lease_id=creds["lease_id"])
    try:
        conn.execute("SELECT 1")
        check("La conexión que estaba abierta se cortó", False, "la sesión sigue viva")
    except psycopg.OperationalError as exc:
        check("La conexión que estaba abierta se cortó", True, first_line(exc))
    try:
        connect(creds).close()
        check("No se puede volver a entrar con esas credenciales", False, "el login funcionó")
    except psycopg.OperationalError as exc:
        check("No se puede volver a entrar con esas credenciales", True, first_line(exc))

    step("8. Sin renovar, las credenciales caducan solas")
    short = new_creds(vault, "efimero")
    connect(short).close()
    check("Recién emitidas funcionan", True, f"{short['username']} ttl={short['ttl']}s")
    wait = short["ttl"] + 3
    print(f"       esperando {wait}s…")
    time.sleep(wait)
    try:
        connect(short).close()
        check("Caducadas: PostgreSQL rechaza el login", False, "el login funcionó")
    except psycopg.OperationalError as exc:
        check("Caducadas: PostgreSQL rechaza el login", True, first_line(exc))

    with connect(creds2) as conn2:
        names = [name for name, _ in dynamic_users(conn2)]
    check(
        "Vault también borró los usuarios revocados y caducados",
        creds["username"] not in names and short["username"] not in names,
        f"quedan: {names}",
    )
    vault.sys.revoke_lease(lease_id=creds2["lease_id"])

    print()
    if failures:
        print(f"{failures} comprobaciones fallaron.")
        return 1
    print("Todas las comprobaciones pasaron.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
