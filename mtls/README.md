# mTLS entre dos servicios (Python) con una CA propia

En TLS normal solo el servidor demuestra quién es. En **mTLS** (TLS mutuo) el
cliente también presenta un certificado, así que cada servicio sabe con quién
habla sin contraseñas, API keys ni tokens: la identidad va en el handshake.

```
                      certs/ca.crt  (CA propia: lo único en lo que confían ambos)
                        │ firma                                │ firma
                        ▼                                      ▼
                  orders.crt (clientAuth)            inventory.crt (serverAuth)

             GET /orders/1                       handshake TLS 1.3
 client.py ───────────────▶ orders_service.py ◀══════════════════════▶ inventory_service.py
                HTTP              :8080         1. inventory presenta su cert        :8443
                                                2. orders lo valida contra la CA
                                                3. orders presenta su cert
                                                4. inventory lo valida contra la CA
                                                5. GET /stock/<sku> ya cifrado
```

| Archivo | Rol |
| --- | --- |
| `generar_certs.sh` | Crea la CA y emite los certificados con OpenSSL. También crea una CA "del atacante" para las pruebas. |
| `inventory_service.py` | Servicio 1. Servidor HTTPS que exige certificado de cliente y autoriza según el nombre que trae. |
| `orders_service.py` | Servicio 2. Llama a inventory presentando su certificado de cliente. |
| `client.py` | Recorre el flujo normal y los intentos que deben fallar. |
| `run_demo.sh` | Genera los certificados si faltan, levanta los dos servicios, corre el cliente y los apaga. |

Solo usa la librería estándar de Python (`ssl`, `http.server`, `http.client`),
así que no hay nada que instalar. Requiere Python 3.11 o superior y OpenSSL 3.

## Cómo ejecutarla

```bash
cd mtls
./run_demo.sh
```

O paso a paso, en tres terminales:

```bash
./generar_certs.sh               # una sola vez
python3 inventory_service.py     # terminal 1
python3 orders_service.py        # terminal 2
python3 client.py                # terminal 3
```

También a mano con `curl`:

```bash
# Con el certificado de orders: 200
curl --cacert certs/ca.crt --cert certs/orders.crt --key certs/orders.key \
  https://localhost:8443/stock/nitrokey-3

# Sin certificado de cliente: el handshake falla (certificate required)
curl --cacert certs/ca.crt https://localhost:8443/stock/nitrokey-3
```

Y para ver el handshake, incluida la lista de CA que el servidor acepta
(`Acceptable client certificate CA names`):

```bash
openssl s_client -connect localhost:8443 -CAfile certs/ca.crt \
  -cert certs/orders.crt -key certs/orders.key </dev/null
```

## Qué demuestra el cliente

| Caso | Resultado esperado | Por qué |
| --- | --- | --- |
| orders consulta a inventory | 200 | Ambos certificados son de la CA y `orders.demo.internal` está autorizado. |
| Cliente sin certificado | TLS rechazado | El servidor usa `CERT_REQUIRED`: la petición HTTP nunca llega a la app. |
| Certificado `orders` firmado por otra CA | TLS rechazado | El nombre es idéntico, pero cualquiera puede escribir un nombre; lo que vale es quién firma. |
| Certificado válido de `billing` | 403 | Autenticado por la CA, pero no está en `ALLOWED_CLIENTS`. |
| Certificado válido de `orders`, llamada directa | 200 | Quien tenga la llave privada de orders *es* orders. |
| Servidor impostor con certificado de otra CA | TLS rechazado | La validación es mutua: orders tampoco habla con un inventory falso. |

## Ideas clave

- **La CA es la raíz de confianza.** Cada servicio carga solo `ca.crt` con
  `load_verify_locations`, no las CA del sistema. Un certificado de una CA
  pública legítima tampoco entra.
- **mTLS es una línea en el servidor:** `ctx.verify_mode = ssl.CERT_REQUIRED`.
  Con `CERT_OPTIONAL` o `CERT_NONE` el servicio vuelve a ser TLS normal.
- **Autenticar no es autorizar.** El handshake dice *quién* es el cliente; la
  app decide *qué* puede hacer. Sin la lista `ALLOWED_CLIENTS`, cualquier
  servicio con certificado de la CA podría leer el stock.
- **La identidad va en el `subjectAltName`**, no en el CN, que está obsoleto
  para nombres de host.
- **`extendedKeyUsage` separa los roles.** El certificado de orders es
  `clientAuth` y el de inventory `serverAuth`: uno no sirve para lo otro.
- **La llave privada nunca sale del servicio.** A la CA solo le llega el CSR
  (la llave pública más el nombre pedido).
- **En TLS 1.3 el rechazo del cliente llega tarde.** El cliente termina su
  handshake antes de que el servidor valide su certificado, así que el error
  aparece al leer la respuesta y no al conectar.

## Simplificaciones de la demo (no usar así en producción)

- La llave de la CA queda en disco junto a las demás y sin contraseña. En
  producción estaría offline o en un HSM (ver `softhsm/` y `nitrokey/`), con
  una CA intermedia para emitir.
- No hay revocación (CRL u OCSP) ni rotación. Lo habitual es usar
  certificados de vida muy corta emitidos automáticamente (SPIFFE/SPIRE,
  cert-manager, Vault PKI) o delegar el mTLS a un service mesh.
- orders expone HTTP sin TLS hacia el cliente final, para que el foco quede
  en la conexión entre servicios.
- Todo corre en `127.0.0.1` y el certificado de inventory incluye `localhost`.
- Servidor HTTP de la librería estándar, no apto para carga real.
