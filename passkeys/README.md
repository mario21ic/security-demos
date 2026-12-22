# Demo de passkeys con WebAuthn

Un servidor Flask (el *relying party*) y una página web que crean una cuenta e inician sesión con una passkey, sin contraseña. Incluye un cliente en Python que hace de autenticador por software para ver cada paso del protocolo y probar ataques sin abrir el navegador.

| Archivo | Papel |
|---|---|
| `app.py` | **Relying party.** Genera los challenges y verifica las respuestas con la librería [`webauthn`](https://github.com/duo-labs/py_webauthn). Guarda usuarios y claves públicas en memoria. |
| `static/index.html` | **Cliente web.** Llama a `navigator.credentials.create()` y `navigator.credentials.get()`. |
| `client_demo.py` | **Autenticador por software.** Registra una passkey, inicia sesión y lanza cinco ataques que el servidor rechaza. |
| `run_demo.sh` | Levanta el servidor, ejecuta `client_demo.py` y lo detiene. |

```
        Registro                                  Inicio de sesión

 navegador        servidor (RP)            navegador        servidor (RP)
    │  POST /register/options │               │  POST /login/options    │
    │────────────────────────►│               │────────────────────────►│
    │  challenge, rp.id, user │               │  challenge, rpId        │
    │◄────────────────────────│               │◄────────────────────────│
    │                         │               │                         │
    │ autenticador: huella o  │               │ autenticador: firma     │
    │ PIN, genera par de      │               │ authenticatorData +     │
    │ claves para este rp.id  │               │ SHA-256(clientDataJSON) │
    │                         │               │                         │
    │  POST /register/verify  │               │  POST /login/verify     │
    │  clave pública          │               │  firma                  │
    │────────────────────────►│               │────────────────────────►│
    │  guarda la clave pública│               │  verifica con la clave  │
    │                         │               │  pública guardada       │
```

## Qué se demuestra

- **Sin secretos en el servidor**: solo se guarda la clave pública de cada passkey. `GET /debug/db` muestra lo que obtendría quien robase la base de datos.
- **Resistencia al phishing**: el navegador escribe el origen real en `clientDataJSON` y la passkey está atada al `rp.id`. Una firma hecha en otro dominio no sirve.
- **Challenge de un solo uso**: el servidor lo saca de la sesión al verificar, así que una respuesta capturada no se puede reenviar.
- **Credenciales descubribles**: con `residentKey: required` el autenticador guarda el usuario y se puede iniciar sesión sin escribirlo.
- **Contador de firmas**: si llega un contador menor o igual al último visto, puede haber una llave clonada y se rechaza.
- **Añadir una passkey exige sesión**: no se puede registrar una passkey sobre una cuenta que ya existe sin haber iniciado sesión en ella.

## Cómo ejecutarlo

```bash
cd passkeys
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### Opción A: en el navegador

```bash
python app.py
```

Abre <http://localhost:8000>. Tiene que ser `localhost` y no `127.0.0.1`: WebAuthn solo funciona en contextos seguros (HTTPS o `localhost`) y el `rp.id` debe ser un dominio.

1. Escribe un usuario y pulsa **Crear cuenta con passkey**. El navegador pedirá huella, PIN o tocar la llave.
2. Pulsa **Cerrar sesión**.
3. Pulsa **Iniciar sesión** con el campo de usuario vacío.

Para probar sin hardware, Chrome trae un autenticador virtual: DevTools, menú de tres puntos, *More tools*, *WebAuthn*, activa *Enable virtual authenticator environment* y añade uno con *Supports resident keys* y *Supports user verification*.

### Opción B: sin navegador

```bash
./run_demo.sh
```

Salida esperada (abreviada):

```
== Registro de alice-d1387e ==
[OK] Registrar una passkey
== Inicio de sesión sin escribir el usuario ==
[OK] Iniciar sesión con la passkey
== Ataques ==
[OK] Replay: reenviar la misma respuesta ya usada
       HTTP 400 No hay un inicio de sesión en curso
[OK] Phishing: la firma se hizo en otro origen (http://localhost.evil.example)
       HTTP 401 Inicio de sesión rechazado: Unexpected client data origin ...
[OK] Suplantación: mismo credential ID, firmado con otra clave privada
       HTTP 401 Inicio de sesión rechazado: Could not verify authentication signature
[OK] Llave clonada: el contador de firmas retrocede
       HTTP 401 Inicio de sesión rechazado: Response sign count of 1 was not greater than current count of 2
[OK] Robo de cuenta: registrar otra passkey sobre un usuario existente sin sesión
       HTTP 409 Ese usuario ya existe. Inicia sesión para añadir otra passkey.
```

`[OK]` significa que el servidor respondió lo esperado: en los ataques, que los rechazó.

## Con una llave física (Nitrokey, YubiKey...)

Cualquier llave con FIDO2 sirve como autenticador externo; entre las Nitrokey, los modelos con FIDO2 son la Nitrokey 3 y la Nitrokey FIDO2. Conéctala, pulsa **Crear cuenta con passkey** y elige la llave USB en el diálogo del navegador. Como la demo pide una credencial descubrible, la llave pedirá su PIN FIDO2 (si no tiene uno, el navegador ofrece crearlo) y la passkey ocupará uno de sus espacios de credenciales residentes.

## Variables de entorno

| Variable | Por defecto | Uso |
|---|---|---|
| `PORT` | `8000` | Puerto del servidor. |
| `RP_ID` | `localhost` | Dominio al que quedan atadas las passkeys. |
| `ORIGIN` | `http://localhost:$PORT` | Origen que el servidor acepta en `clientDataJSON`. |
| `SECRET_KEY` | aleatoria | Clave que firma la cookie de sesión. |

Para publicarlo en un dominio real hace falta HTTPS, por ejemplo `RP_ID=demo.example.com ORIGIN=https://demo.example.com`.

## Limitaciones de la demo

- Todo vive en memoria; al reiniciar el servidor se pierden cuentas y passkeys.
- No hay recuperación de cuenta ni borrado de passkeys.
- No se valida la attestation (`attestation: none`), así que no se comprueba el fabricante del autenticador. Es lo habitual en sitios de consumo.
- Las passkeys sincronizadas (iCloud, Google) suelen enviar el contador a 0; en ese caso la comprobación de clonado no aplica.
- `/debug/db` existe solo con fines didácticos.
