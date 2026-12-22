"""Login con tres niveles de protección contra fuerza bruta.

  POST /v1/login  sin ningún límite (vulnerable)
  POST /v2/login  límite por IP, pero confía en X-Forwarded-For (se evade)
  POST /v3/login  límite por IP real + bloqueo temporal por cuenta

Los limitadores viven en memoria para que se vea el algoritmo completo.
"""
import hmac
import math
import os
import threading
import time
from collections import defaultdict, deque

from flask import Flask, jsonify, request

PORT = int(os.environ.get("PORT", "5010"))

# Límite por IP: como máximo IP_LIMIT intentos cada IP_WINDOW segundos.
IP_LIMIT = int(os.environ.get("IP_LIMIT", "10"))
IP_WINDOW = float(os.environ.get("IP_WINDOW", "10"))

# Bloqueo por cuenta: tras ACCOUNT_MAX_FAILURES fallos dentro de
# ACCOUNT_WINDOW segundos, la cuenta se bloquea ACCOUNT_LOCK_BASE segundos.
# Cada bloqueo seguido dura el doble que el anterior, hasta ACCOUNT_LOCK_MAX.
ACCOUNT_MAX_FAILURES = int(os.environ.get("ACCOUNT_MAX_FAILURES", "5"))
ACCOUNT_WINDOW = float(os.environ.get("ACCOUNT_WINDOW", "60"))
ACCOUNT_LOCK_BASE = float(os.environ.get("ACCOUNT_LOCK_BASE", "5"))
ACCOUNT_LOCK_MAX = float(os.environ.get("ACCOUNT_LOCK_MAX", "300"))

# Usuarios de prueba. En una app real serían hashes (Argon2, scrypt), no texto plano.
USERS = {
    "alice": "sunshine42",
    "bob": "correct-horse-battery",
}


class SlidingWindowLimiter:
    """Ventana deslizante: guarda la hora de cada intento aceptado por clave."""

    def __init__(self, limit: int, window: float):
        self.limit = limit
        self.window = window
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str) -> float:
        """Registra un intento. Devuelve 0 si pasa, o los segundos que faltan si no."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                # Los intentos rechazados no se registran: no alargan la espera.
                return hits[0] + self.window - now
            hits.append(now)
            return 0.0


class AccountLockout:
    """Bloqueo temporal por cuenta, con espera que se duplica en cada bloqueo."""

    def __init__(self, max_failures: int, window: float, base: float, cap: float):
        self.max_failures = max_failures
        self.window = window
        self.base = base
        self.cap = cap
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._locked_until: dict[str, float] = {}
        self._lock_count: dict[str, int] = defaultdict(int)
        self._lock = threading.Lock()

    def retry_after(self, key: str) -> float:
        """Segundos que faltan para que la cuenta se desbloquee (0 si está libre)."""
        with self._lock:
            return max(0.0, self._locked_until.get(key, 0.0) - time.monotonic())

    def failure(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            failures = self._failures[key]
            while failures and failures[0] <= now - self.window:
                failures.popleft()
            failures.append(now)
            if len(failures) >= self.max_failures:
                duration = min(self.cap, self.base * 2 ** self._lock_count[key])
                self._locked_until[key] = now + duration
                self._lock_count[key] += 1
                failures.clear()

    def success(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)
            self._lock_count.pop(key, None)


app = Flask(__name__)

v2_ip_limiter = SlidingWindowLimiter(IP_LIMIT, IP_WINDOW)
v3_ip_limiter = SlidingWindowLimiter(IP_LIMIT, IP_WINDOW)
v3_accounts = AccountLockout(
    ACCOUNT_MAX_FAILURES, ACCOUNT_WINDOW, ACCOUNT_LOCK_BASE, ACCOUNT_LOCK_MAX
)


def read_credentials() -> tuple[str, str]:
    data = request.get_json(silent=True) or {}
    return str(data.get("username", "")), str(data.get("password", ""))


def check_password(username: str, password: str) -> bool:
    # Se compara siempre, exista o no el usuario, y en tiempo constante,
    # para no revelar por el tiempo de respuesta qué usuarios existen.
    expected = USERS.get(username, "")
    ok = hmac.compare_digest(password.encode(), expected.encode())
    return ok and username in USERS


def ok_response(username: str):
    return jsonify(message=f"Bienvenido, {username}")


def unauthorized():
    # Mismo mensaje para usuario inexistente y contraseña incorrecta.
    return jsonify(error="Usuario o contraseña incorrectos"), 401


def too_many(reason: str, retry_after: float):
    seconds = math.ceil(retry_after)
    resp = jsonify(
        error="Demasiados intentos, espera antes de reintentar",
        reason=reason,
        retry_after=seconds,
    )
    resp.status_code = 429
    resp.headers["Retry-After"] = str(seconds)
    return resp


@app.post("/v1/login")
def login_v1():
    """Vulnerable: cualquiera puede probar contraseñas sin parar."""
    username, password = read_credentials()
    if check_password(username, password):
        return ok_response(username)
    return unauthorized()


@app.post("/v2/login")
def login_v2():
    """Límite por IP mal hecho: la IP sale de un header que controla el cliente."""
    forwarded = request.headers.get("X-Forwarded-For", "")
    client_ip = forwarded.split(",")[0].strip() or request.remote_addr

    wait = v2_ip_limiter.hit(client_ip)
    if wait:
        return too_many("ip", wait)

    username, password = read_credentials()
    if check_password(username, password):
        return ok_response(username)
    return unauthorized()


@app.post("/v3/login")
def login_v3():
    """Límite por IP de la conexión real, más bloqueo temporal por cuenta."""
    # remote_addr es la IP de la conexión TCP; el cliente no puede inventarla
    # con un header. Detrás de un proxy propio se usaría ProxyFix indicando
    # cuántos proxies de confianza hay, nunca el header a ciegas.
    wait = v3_ip_limiter.hit(request.remote_addr)
    if wait:
        return too_many("ip", wait)

    username, password = read_credentials()
    account = username.strip().lower()

    # Con la cuenta bloqueada no se evalúa la contraseña, ni siquiera la
    # correcta: si se evaluara, el atacante seguiría pudiendo adivinarla.
    wait = v3_accounts.retry_after(account)
    if wait:
        return too_many("account", wait)

    if check_password(username, password):
        v3_accounts.success(account)
        return ok_response(username)

    # Se cuentan también los fallos de usuarios inexistentes, para que la
    # respuesta no delate cuáles existen.
    v3_accounts.failure(account)
    return unauthorized()


@app.get("/health")
def health():
    return jsonify(status="ok")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=PORT, threaded=True)
