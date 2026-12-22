# Rate limiting contra fuerza bruta (Python)

Demo de un ataque de diccionario contra un login, y de cómo lo frena un límite
de intentos. El mismo login existe en tres versiones para comparar: sin
protección, con una protección que se puede evadir, y con una que resiste.

```
                POST /v1/login   sin límite ─────────────────────────▶ contraseña encontrada
  attack.py ──▶ POST /v2/login   límite por IP (X-Forwarded-For) ────▶ se evade rotando el header
  (diccionario) POST /v3/login   IP real + bloqueo por cuenta ───────▶ 429 Too Many Requests
                                                                        app.py :5010
```

| Archivo | Rol |
| --- | --- |
| `app.py` | App Flask con los tres logins y los dos limitadores, escritos a mano y en memoria. |
| `attack.py` | Ataque de diccionario de 30 contraseñas contra el usuario `alice`. |
| `run_demo.sh` | Levanta la app, corre el ataque y la apaga. |

## Cómo ejecutarla

```bash
cd rate-limiting
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
./run_demo.sh
```

O paso a paso, en dos terminales:

```bash
python3 app.py       # terminal 1
python3 attack.py    # terminal 2
```

También a mano con `curl`. El sexto intento fallido seguido devuelve 429:

```bash
for i in $(seq 1 7); do
  curl -s -o /dev/null -w "%{http_code}\n" -X POST http://127.0.0.1:5010/v3/login \
    -H 'Content-Type: application/json' \
    -d '{"username":"bob","password":"intento-'$i'"}'
done

curl -si -X POST http://127.0.0.1:5010/v3/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"bob","password":"otra"}' | grep -iE '^(HTTP|Retry-After)'
```

Usuarios de prueba: `alice` / `sunshine42` y `bob` / `correct-horse-battery`.

## Qué demuestra el ataque

| Caso | Resultado | Por qué |
| --- | --- | --- |
| 1. `/v1` sin límite | Contraseña encontrada en 25 intentos y menos de un segundo | Nada impide probar el diccionario completo. |
| 2. `/v2`, ataque directo | 10 intentos con 401 y el resto 429 | El límite por IP corta al atacante que usa una sola IP. |
| 3. `/v2`, rotando `X-Forwarded-For` | Contraseña encontrada | La app toma la IP de un header que escribe el cliente, así que cada petición parece venir de una IP nueva. |
| 4. `/v3`, rotando `X-Forwarded-For` | 5 intentos con 401 y el resto 429 | La IP sale de la conexión real, y además la cuenta se bloquea tras 5 fallos. |
| 5. `/v3`, alice con su contraseña real | 200 después de esperar lo que dice `Retry-After` | El bloqueo es temporal: la dueña de la cuenta recupera el acceso. |

En el caso 4, la respuesta 429 trae el campo `reason` con el valor `account` o
`ip`, según cuál de las dos reglas la produjo.

## Las dos reglas de `/v3`

| Regla | Valor por defecto | Variables de entorno |
| --- | --- | --- |
| Por IP: ventana deslizante | 10 intentos cada 10 s | `IP_LIMIT`, `IP_WINDOW` |
| Por cuenta: bloqueo temporal | 5 fallos en 60 s bloquean 5 s, y cada bloqueo seguido dura el doble (máximo 300 s) | `ACCOUNT_MAX_FAILURES`, `ACCOUNT_WINDOW`, `ACCOUNT_LOCK_BASE`, `ACCOUNT_LOCK_MAX` |

Los valores son cortos para que la demo termine en unos 10 segundos. En una
app real serían minutos, no segundos.

## Ideas clave

- **El límite por IP solo no alcanza.** Un atacante con muchas IP (una botnet, proxies) reparte los intentos. El límite por cuenta lo frena aunque cada petición llegue desde una IP distinta.
- **El límite por cuenta solo tampoco.** No detiene el *password spraying*: una misma contraseña común probada contra miles de cuentas. Para eso sirve el límite por IP.
- **No confíes en `X-Forwarded-For` a ciegas.** Es un header que el cliente puede inventar. Usa la IP de la conexión, y si hay un proxy propio delante, configura cuántos proxies de confianza hay (`ProxyFix` en Flask).
- **Bloqueo temporal, no permanente.** Un bloqueo permanente deja al atacante dejar fuera a cualquier usuario con solo fallar a propósito. Con espera creciente, el ataque se vuelve lento y la cuenta vuelve sola.
- **Con la cuenta bloqueada no se evalúa la contraseña**, ni siquiera la correcta. Si se evaluara, el bloqueo no frenaría nada.
- **Responde 429 con `Retry-After`**, para que los clientes legítimos sepan cuánto esperar.
- **Mismo mensaje para usuario inexistente y contraseña incorrecta**, y los fallos de usuarios inexistentes también cuentan. Así el login no revela qué cuentas existen.
- **El rate limiting es una capa más.** Se combina con segundo factor, contraseñas no filtradas y alertas ante muchos 401 o 429.

## Simplificaciones de la demo (no usar así en producción)

- Los contadores están en memoria: se pierden al reiniciar y no se comparten entre varios procesos. En producción irían en Redis (por ejemplo con Flask-Limiter) o en el proxy o WAF (nginx `limit_req`, Cloudflare).
- Las claves de los contadores nunca se borran, así que la memoria crece con cada IP o usuario nuevo.
- Usuarios y contraseñas en texto plano dentro del código.
- HTTP sin TLS en `127.0.0.1`, servidor de desarrollo de Flask.
- `attack.py` es solo para esta demo. No lo apuntes a sistemas que no sean tuyos.
