# Segundo factor con TOTP (Python)

Demo de un login en dos pasos: contraseña y después un código de 6 dígitos que
cambia cada 30 segundos (TOTP, RFC 6238), como el de Google Authenticator.
Incluye el alta con código QR, códigos de recuperación y los ataques típicos
que el servidor debe rechazar.

```
  ALTA (una sola vez)
  client.py ── POST /2fa/setup ──────────────▶ app.py :5010
            ◀── secreto + URI otpauth:// (QR) ──  (guarda el secreto como "pendiente")
            ── POST /2fa/confirm + código ────▶  (lo activa si el código es correcto)
            ◀── códigos de recuperación ───────

  LOGIN
  client.py ── 1. POST /login (usuario + contraseña) ─▶ app.py
            ◀── mfa_token (todavía NO es una sesión) ──
            ── 2. POST /login/2fa (mfa_token + código) ▶  (verifica código, reuso y bloqueo)
            ◀── access_token (sesión completa) ────────
```

El servidor y el teléfono comparten un secreto. Los dos calculan
`HMAC-SHA1(secreto, hora_actual // 30)` y lo recortan a 6 dígitos. Si coinciden,
quien escribe el código tiene el teléfono. El secreto solo viaja una vez, en el QR.

| Archivo | Rol |
| --- | --- |
| `totp.py` | TOTP escrito a mano con la librería estándar (`hmac`, `hashlib`), para ver el algoritmo. |
| `app.py` | App web con login en dos pasos, alta del 2FA, anti-reuso, bloqueo y códigos de recuperación. |
| `client.py` | Recorre el alta, el login normal y los ataques. Usa `pyotp` como si fuera la app del teléfono. |
| `run_demo.sh` | Levanta la app, corre el cliente y la apaga. |

Que `client.py` genere los códigos con `pyotp` y `app.py` los verifique con
`totp.py` demuestra que son compatibles: es un estándar, no algo propio de una app.

## Cómo ejecutarla

```bash
cd totp
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
./run_demo.sh
```

Para comprobar `totp.py` contra los vectores de prueba del RFC 6238:

```bash
python3 totp.py
```

### Con tu teléfono

```bash
./run_demo.sh --manual
```

Muestra el QR en la terminal. Escanéalo con Google Authenticator, Aegis,
1Password o similar y escribe el código que aparezca. Después te pide iniciar
sesión otra vez con un código nuevo (el del alta ya no sirve).

Usuarios de prueba: `alice` / `alice123` y `bob` / `bob123`.

## Qué demuestra el cliente

| Caso | Respuesta esperada | Por qué |
| --- | --- | --- |
| alice entra solo con contraseña, antes del alta | 200 | Aún no tiene segundo factor. |
| Confirmar el alta con un código incorrecto | 401 | El 2FA no se activa hasta probar que la app funciona; evita dejar al usuario fuera. |
| Confirmar con el código del teléfono | 200 | Se activa y se entregan los códigos de recuperación, una única vez. |
| Solo contraseña, ya con 2FA | 200 con `mfa_token` | La contraseña robada no alcanza: no hay `access_token`. |
| Usar el `mfa_token` en `/profile` | 401 | No es una sesión; solo permite intentar el segundo paso. |
| Código inventado | 401 | No coincide con ninguna ventana aceptada. |
| Código de hace 5 minutos | 401 | Solo se acepta la ventana actual y una a cada lado. |
| Reutilizar el código del alta | 401 | El servidor recuerda la última ventana usada. |
| Código con el reloj adelantado 30 s | 200 | Tolerancia de una ventana para relojes desfasados. |
| Ese mismo código otra vez | 401 | Cada código sirve una sola vez, aunque siga vigente. |
| Código de recuperación | 200 | Alternativa si se pierde el teléfono. |
| El mismo código de recuperación | 401 | Es de un solo uso. |
| 5 códigos incorrectos seguidos para bob | 401 | Cada fallo cuenta. |
| Sexto intento | 429 | Segundo factor bloqueado 60 s (`LOCK_SECONDS`). |
| Código correcto durante el bloqueo | 429 | El bloqueo es por usuario, no por intento. |

## Ideas clave

- **Algo que sabes + algo que tienes.** La contraseña se puede filtrar o adivinar; el código prueba que además tienes el dispositivo con el secreto.
- **TOTP es HMAC sobre la hora.** No hay red entre el teléfono y el servidor: solo un secreto compartido y relojes parecidos.
- **6 dígitos son solo un millón de combinaciones.** Sin límite de intentos se rompe por fuerza bruta en minutos. El bloqueo es parte del diseño, no un extra.
- **Un código, un uso.** Guardar la última ventana aceptada impide que alguien que vio el código lo repita dentro de sus 30 segundos.
- **Tolerancia mínima.** Aceptar una ventana a cada lado cubre relojes desfasados. Cada ventana extra le regala más códigos válidos al atacante.
- **El paso intermedio no es una sesión.** Tras la contraseña solo se entrega un `mfa_token` de 2 minutos que no abre ningún recurso.
- **Códigos de recuperación.** De un solo uso y guardados como hash, igual que una contraseña.
- **TOTP no resiste phishing en tiempo real.** Una página falsa puede pedir el código y usarlo al instante. Para eso existen las passkeys (WebAuthn), que atan la credencial al dominio.

## Simplificaciones de la demo (no usar así en producción)

- Usuarios, sesiones y secretos TOTP en memoria; al reiniciar `app.py` se pierde todo.
- Contraseñas en texto plano dentro del código. En producción irían con Argon2.
- El secreto TOTP se guarda sin cifrar. El servidor necesita leerlo, así que no se puede hashear: en producción se cifra con una llave de un KMS o HSM.
- HTTP sin TLS en `127.0.0.1`, servidor de desarrollo de Flask. El QR y los códigos viajarían en claro.
- No hay límite de intentos en el paso de la contraseña ni por dirección IP.
- No hay forma de desactivar el 2FA ni de regenerar los códigos de recuperación.
- En producción conviene una librería mantenida (`pyotp`) en lugar de `totp.py`, que está aquí para enseñar el algoritmo.
