# Certificado autofirmado con OpenSSL

Demo para generar un certificado TLS autofirmado con OpenSSL en Ubuntu 26.04 LTS,
inspeccionarlo y probarlo con un servidor HTTPS local.

Un certificado autofirmado está firmado con su propia llave privada, no por una
autoridad certificadora (CA). Sirve para desarrollo, laboratorios y servicios
internos. No sirve para sitios públicos, porque ningún navegador confía en él
por defecto.

## Instalación

OpenSSL viene instalado en Ubuntu. Si faltara:
```
sudo apt update
sudo apt install -y openssl

openssl version
```

## Demo rápida

```
./generar_certificado.sh
```

También acepta el dominio y los días de validez:
```
./generar_certificado.sh miapp.local 90
```

El script deja la llave y el certificado en `certs/`, que está en `.gitignore`
para que la llave privada nunca termine en el repositorio.

## Paso a paso

### 1. Generar la llave privada

Curva elíptica P-256 (rápida y aceptada en todos lados):
```
mkdir -p certs
openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out certs/demo.local.key
chmod 600 certs/demo.local.key
```

Alternativa con RSA de 4096 bits:
```
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:4096 -out certs/demo.local.key
```

### 2. Generar el certificado autofirmado

```
openssl req -x509 -new -key certs/demo.local.key -sha256 -days 365 \
  -subj "/C=PE/ST=Lima/L=Lima/O=Security Demos/OU=Demo/CN=demo.local" \
  -addext "subjectAltName=DNS:demo.local,DNS:*.demo.local,DNS:localhost,IP:127.0.0.1" \
  -addext "basicConstraints=critical,CA:FALSE" \
  -addext "keyUsage=critical,digitalSignature" \
  -addext "extendedKeyUsage=serverAuth" \
  -out certs/demo.local.crt
```

Qué hace cada opción:

| Opción | Para qué sirve |
| --- | --- |
| `-x509` | Emite un certificado autofirmado en lugar de una solicitud (CSR) |
| `-key` | Llave privada con la que se firma |
| `-days 365` | Validez en días |
| `-subj` | Datos del sujeto, sin preguntas interactivas |
| `subjectAltName` | Nombres e IPs válidos. Los clientes modernos ignoran el `CN` y solo miran este campo |
| `basicConstraints=CA:FALSE` | El certificado no puede firmar otros certificados |
| `keyUsage` y `extendedKeyUsage` | Lo limitan a autenticar un servidor TLS |

### Todo en un solo comando

Llave y certificado a la vez. `-noenc` deja la llave sin contraseña:
```
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -noenc \
  -keyout certs/demo.local.key -out certs/demo.local.crt -sha256 -days 365 \
  -subj "/CN=demo.local" \
  -addext "subjectAltName=DNS:demo.local,DNS:localhost,IP:127.0.0.1"
```

Si quitas `-noenc`, OpenSSL pide una contraseña y cifra la llave privada.

### 3. Inspeccionar el certificado

```
openssl x509 -in certs/demo.local.crt -noout -text

openssl x509 -in certs/demo.local.crt -noout -subject -issuer -dates -fingerprint -sha256
openssl x509 -in certs/demo.local.crt -noout -ext subjectAltName
```

En un autofirmado, `subject` e `issuer` son iguales.

### 4. Comprobar que la llave y el certificado hacen pareja

Los dos hashes deben ser idénticos:
```
openssl x509 -in certs/demo.local.crt -noout -pubkey | openssl sha256
openssl pkey -in certs/demo.local.key -pubout | openssl sha256
```

### 5. Probarlo con un servidor HTTPS

En una terminal:
```
openssl s_server -accept 8443 -cert certs/demo.local.crt -key certs/demo.local.key -www
```

En otra terminal, sin confiar en el certificado, falla con `self-signed certificate`:
```
curl --resolve demo.local:8443:127.0.0.1 https://demo.local:8443/
```

Indicando el certificado como confiable, funciona:
```
curl --cacert certs/demo.local.crt --resolve demo.local:8443:127.0.0.1 https://demo.local:8443/

openssl s_client -connect 127.0.0.1:8443 -servername demo.local \
  -CAfile certs/demo.local.crt -verify_hostname demo.local </dev/null
```

`s_client` debe terminar con `Verify return code: 0 (ok)`.

### 6. Confiar en el certificado en todo el sistema (opcional)

```
sudo cp certs/demo.local.crt /usr/local/share/ca-certificates/demo.local.crt
sudo update-ca-certificates

echo "127.0.0.1 demo.local" | sudo tee -a /etc/hosts
curl https://demo.local:8443/
```

Para quitarlo:
```
sudo rm /usr/local/share/ca-certificates/demo.local.crt
sudo update-ca-certificates --fresh
```

Firefox y Chrome usan su propio almacén de certificados, así que ahí hay que
importarlo desde la configuración del navegador.

## Otros formatos

```
# PEM a DER
openssl x509 -in certs/demo.local.crt -outform der -out certs/demo.local.der

# PKCS#12 (llave + certificado en un archivo, pide contraseña)
openssl pkcs12 -export -inkey certs/demo.local.key -in certs/demo.local.crt \
  -name demo.local -out certs/demo.local.p12
```

## Notas

- Los comandos usan la sintaxis de OpenSSL 3.x, que es la que trae Ubuntu 26.04 LTS.
- La llave privada (`.key`) no se comparte ni se sube a git. El certificado (`.crt`) sí es público.
- Los navegadores rechazan certificados de servidor con más de 398 días de validez, incluso si son de confianza.
