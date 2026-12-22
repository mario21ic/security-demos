# Hashes, contraseñas y HMAC (Python)

Demo en tres partes sobre funciones hash: qué garantizan, por qué MD5 no sirve
para guardar contraseñas y Argon2id sí, y cómo autenticar mensajes con HMAC.

| Archivo | Qué muestra | Dependencias |
| --- | --- | --- |
| `01_hashes.py` | MD5, SHA-1, SHA-2, SHA-3 y BLAKE2: efecto avalancha, velocidad y una colisión real de MD5. | Solo librería estándar |
| `02_passwords.py` | Una tabla de usuarios "filtrada" atacada con diccionario: MD5, MD5 con sal, PBKDF2, bcrypt, scrypt y Argon2id. | `argon2-cffi`, `bcrypt` |
| `03_hmac.py` | Extensión de longitud contra `sha256(secreto + mensaje)`, HMAC, comparación en tiempo constante, firma de webhooks y BLAKE2 con llave. | Solo librería estándar |
| `run_demo.sh` | Ejecuta las tres partes seguidas (unos 5 segundos). | |

## Cómo ejecutarla

```bash
cd hashing
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
./run_demo.sh
```

O cada parte por separado: `python3 01_hashes.py`, `python3 02_passwords.py`, `python3 03_hmac.py`.

Necesita Python 3.9 o superior. `02_passwords.py` usa unos 130 MiB de RAM durante la medida de scrypt.

## Parte 1: hashes de propósito general

| Algoritmo | Salida | Estado | Uso típico |
| --- | --- | --- | --- |
| MD5 | 128 bits | Roto: colisiones en segundos | Ninguno donde haya un adversario |
| SHA-1 | 160 bits | Roto: colisión práctica (SHAttered, 2017) | Solo compatibilidad |
| SHA-256 / SHA-512 | 256 / 512 bits | Seguro | Firmas, certificados, integridad |
| SHA3-256 | 256 bits | Seguro | Alternativa a SHA-2 con otro diseño (esponja) |
| BLAKE2b / BLAKE2s | hasta 512 / 256 bits | Seguro | Integridad rápida, MAC con llave |

El script calcula el hash de dos mensajes de 128 bytes que difieren en 6 bytes
(el par publicado por Wang y Yu en 2004) y muestra que su MD5 es idéntico,
mientras que SHA-1 y SHA-256 sí los distinguen.

También mide la velocidad de cada algoritmo. Todos procesan cientos de MB por
segundo, que es justo lo que se quiere para archivos y lo que no se quiere para
contraseñas.

## Parte 2: contraseñas

La tabla de usuarios se guarda de tres formas y se ataca con un diccionario de
8 280 candidatas (palabras comunes con años, números y símbolos):

| Esquema | Qué pasa |
| --- | --- |
| MD5 sin sal | Dos usuarios con la misma contraseña tienen el mismo hash. Un solo recorrido del diccionario rompe 4 de 5 cuentas en milisegundos. |
| MD5 con sal | Los hashes ya son distintos y las tablas precalculadas no sirven, pero cada intento sigue costando un microsegundo. Mismas 4 cuentas rotas. |
| PBKDF2, bcrypt, scrypt, Argon2id | Cada intento cuesta entre decenas y cientos de milisegundos. |

Resultado de la comparativa en la máquina donde se probó (1 proceso; varía según el equipo):

| Algoritmo | Parámetros | Memoria | Por intento | Recorrer rockyou.txt para 1 usuario |
| --- | --- | --- | --- | --- |
| MD5 | 1 pasada | no | 1 µs | 7 s |
| PBKDF2-HMAC-SHA256 | 600 000 iteraciones | no | 98 ms | 16 días |
| bcrypt | coste 12 | 4 KiB | 275 ms | 46 días |
| scrypt | N=2^17, r=8, p=1 | 128 MiB | 330 ms | 55 días |
| Argon2id | m=64 MiB, t=3, p=4 | 64 MiB | 54 ms | 9 días |

Argon2id sale más rápido aquí porque usa 4 hilos en cada cálculo. Su ventaja
real es la memoria: cada intento en paralelo necesita sus propios 64 MiB, y eso
es lo que encarece el ataque con GPU o ASIC, donde MD5 alcanza miles de millones
de intentos por segundo.

La última sección muestra Argon2id en uso:

- El formato `$argon2id$v=19$m=65536,t=3,p=4$<sal>$<hash>`: algoritmo, parámetros y sal viajan con el hash, en una sola columna.
- `verify` con contraseña correcta e incorrecta.
- `check_needs_rehash` para subir el coste más adelante sin forzar un cambio de contraseña.
- Migración de una tabla en MD5: se verifica con MD5 una última vez en el login y se reemplaza por Argon2id.

### Qué elegir

1. **Argon2id** para sistemas nuevos. Mínimo recomendado por OWASP: 19 MiB, 2 pasadas, 1 hilo. El valor por defecto de `argon2-cffi` (64 MiB, 3 pasadas, 4 hilos) es el perfil de RFC 9106 para poca memoria.
2. **scrypt** si no hay Argon2id disponible.
3. **bcrypt** en sistemas existentes, con coste 10 o más. Ignora lo que pase de 72 bytes de contraseña.
4. **PBKDF2-HMAC-SHA256** con 600 000 iteraciones si se exige FIPS.

Ajusta el coste hasta que un login tarde lo que tu servidor pueda permitirse (0,2 a 0,5 s es habitual).

## Parte 3: HMAC

| Sección | Resultado |
| --- | --- |
| Hash solo | No autentica: el atacante cambia el mensaje y recalcula el hash. |
| `sha256(secreto + mensaje)` | El script falsifica un mensaje con `&destino=mallory&pagar=9999` añadido y una firma válida, sin conocer el secreto (extensión de longitud). |
| HMAC-SHA256 | Rechaza el mensaje modificado, la firma con otro secreto y el mismo intento de extensión. |
| Comparación | Una comparación con salida temprana tarda más cuantos más bytes acierta el atacante. `hmac.compare_digest` tarda siempre lo mismo. |
| Webhook | Firma de `timestamp.cuerpo`. Rechaza cuerpo alterado, timestamp alterado y reenvío fuera de la ventana de 5 minutos. |
| Alternativas | BLAKE2 con llave y SHA-3 no sufren extensión de longitud. Tabla de qué usar para cada necesidad. |

Para el ataque de extensión de longitud el script incluye un SHA-256 mínimo en
Python, porque `hashlib` no permite continuar desde un estado interno elegido.
Ese código es solo didáctico.

## Ideas clave

- **Hash, MAC y hash de contraseñas son tres herramientas distintas.** SHA-256 para integridad, HMAC para autenticidad con secreto compartido, Argon2id para contraseñas.
- **La sal evita el ataque masivo, el coste evita el ataque individual.** Hacen falta las dos cosas, y las librerías de Argon2, bcrypt y scrypt ya generan la sal.
- **MD5 y SHA-256 son igual de malos para contraseñas.** El problema no es la colisión, es la velocidad.
- **Nunca `hash(secreto + mensaje)`.** Usa `hmac.new(...)` y compara con `hmac.compare_digest`.
- **HMAC no es una firma digital.** Quien puede verificar también puede firmar. Si el verificador no debe poder emitir, hace falta RSA o Ed25519 (ver [`../jwt`](../jwt)).
- **Ningún hash salva una contraseña débil.** `123456` cae en el primer intento con cualquier algoritmo. Complementa con límite de intentos y rechazo de contraseñas filtradas.

## Simplificaciones de la demo (no usar así en producción)

- Las contraseñas de ejemplo están en el código y el diccionario es pequeño. Un atacante real usa listas como rockyou.txt con reglas de mutación, en GPU.
- Las velocidades se miden en Python y en un solo proceso. Sirven para comparar órdenes de magnitud, no como benchmark.
- El secreto de HMAC se genera en cada ejecución. En producción vive en un gestor de secretos y se rota.
- El receptor del webhook no guarda los identificadores ya vistos, así que un reenvío dentro de la ventana de 5 minutos pasaría.

## Referencias

- [OWASP Password Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)
- [RFC 9106: Argon2](https://www.rfc-editor.org/rfc/rfc9106) y [RFC 2104: HMAC](https://www.rfc-editor.org/rfc/rfc2104)
- [SHAttered](https://shattered.io/): la primera colisión práctica de SHA-1
