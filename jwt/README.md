# JWT entre dos apps (Python)

Demo de cómo una app emite JSON Web Tokens y otra app distinta los verifica,
sin compartir ningún secreto entre ellas.

```
                1. POST /login (usuario + contraseña)
  client.py  ───────────────────────────────────────────▶  auth_service.py  :5001
      │      ◀───────────────────────────────────────────  (firma con llave PRIVADA, RS256)
      │                2. JWT firmado                              ▲
      │                                                            │ 4. GET /.well-known/jwks.json
      │      3. GET /orders  + Authorization: Bearer <JWT>         │    (solo la llave PÚBLICA)
      └──────────────────────────────────────────────────▶  orders_service.py :5002
                                                            (verifica firma, iss, aud, exp)
```

| Archivo | Rol |
| --- | --- |
| `auth_service.py` | App 1. Valida credenciales y emite el JWT. Publica su llave pública como JWKS. |
| `orders_service.py` | App 2. API protegida. Verifica cada token con la llave pública del emisor. |
| `client.py` | Recorre el flujo normal y varios ataques típicos que la API debe rechazar. |
| `run_demo.sh` | Levanta las dos apps, corre el cliente y las apaga. |

## Cómo ejecutarla

```bash
cd jwt
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
./run_demo.sh
```

O paso a paso, en tres terminales:

```bash
python3 auth_service.py      # terminal 1
python3 orders_service.py    # terminal 2
python3 client.py            # terminal 3
```

También a mano con `curl`:

```bash
TOKEN=$(curl -s -X POST http://127.0.0.1:5001/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"alice","password":"alice123"}' | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')

curl -s http://127.0.0.1:5002/orders -H "Authorization: Bearer $TOKEN"
```

Usuarios de prueba: `alice` / `alice123` (rol `user`) y `bob` / `bob123` (rol `admin`).

## Qué demuestra el cliente

| Caso | Respuesta esperada | Por qué |
| --- | --- | --- |
| Token válido de alice en `/orders` | 200 | Firma, emisor, audiencia y expiración correctos. |
| alice en `/admin/orders` | 403 | Autenticada, pero el claim `role` no alcanza. |
| bob en `/admin/orders` | 200 | Tiene `role=admin`. |
| Sin token | 401 | Falta el header `Authorization`. |
| Payload modificado (`role=admin`) | 401 | La firma ya no coincide con el contenido. |
| `alg=none` (sin firma) | 401 | La API solo acepta `RS256`. |
| Confusión RS256 a HS256 | 401 | Firmar con la llave pública como secreto HMAC no sirve si el algoritmo está fijado. |
| Token con `aud=billing-api` | 401 | Token legítimo, pero emitido para otra app. |
| Token expirado | 401 | `exp` ya pasó. |

## Ideas clave

- **Un JWT está firmado, no cifrado.** El payload es base64url y cualquiera puede leerlo. No pongas secretos dentro.
- **Asimétrico (RS256) entre apps.** Solo el emisor tiene la llave privada. Con HS256 todas las apps compartirían el mismo secreto y cualquiera de ellas podría fabricar tokens.
- **El verificador fija el algoritmo.** `algorithms=["RS256"]` en `jwt.decode`, nunca el `alg` que trae el token.
- **Validar `iss`, `aud` y `exp` siempre.** La firma sola solo dice quién lo emitió, no para quién ni hasta cuándo.
- **Tokens de vida corta.** Un JWT no se puede revocar fácilmente; aquí duran 5 minutos (`TOKEN_TTL_SECONDS`).

## Simplificaciones de la demo (no usar así en producción)

- Las llaves RSA se generan en memoria al arrancar; al reiniciar `auth_service.py` los tokens anteriores dejan de ser válidos. En producción irían en un HSM o KMS, con rotación.
- Usuarios y contraseñas en texto plano dentro del código.
- HTTP sin TLS en `127.0.0.1`, servidor de desarrollo de Flask.
- El parámetro `ttl_seconds` del login existe solo para mostrar la expiración.
- No hay refresh tokens ni revocación.
