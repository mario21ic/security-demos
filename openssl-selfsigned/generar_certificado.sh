#!/bin/bash
# Demo: generar un certificado autofirmado con OpenSSL (Ubuntu 26.04 LTS)
#
# Uso:
#   ./generar_certificado.sh [dominio] [dias]
# Ejemplo:
#   ./generar_certificado.sh demo.local 365
set -euo pipefail

DOMINIO="${1:-demo.local}"
DIAS="${2:-365}"
SALIDA="certs"

mkdir -p "$SALIDA"
KEY="$SALIDA/$DOMINIO.key"
CRT="$SALIDA/$DOMINIO.crt"

echo "==> Version de OpenSSL"
openssl version

echo "==> 1. Generando llave privada (EC P-256)"
openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out "$KEY"
chmod 600 "$KEY"

echo "==> 2. Generando certificado autofirmado para $DOMINIO ($DIAS dias)"
openssl req -x509 -new -key "$KEY" -sha256 -days "$DIAS" \
  -subj "/C=PE/ST=Lima/L=Lima/O=Security Demos/OU=Demo/CN=$DOMINIO" \
  -addext "subjectAltName=DNS:$DOMINIO,DNS:*.$DOMINIO,DNS:localhost,IP:127.0.0.1" \
  -addext "basicConstraints=critical,CA:FALSE" \
  -addext "keyUsage=critical,digitalSignature" \
  -addext "extendedKeyUsage=serverAuth" \
  -out "$CRT"

echo "==> 3. Inspeccionando el certificado"
openssl x509 -in "$CRT" -noout -subject -issuer -dates -fingerprint -sha256 \
  -ext subjectAltName,basicConstraints,keyUsage,extendedKeyUsage

echo "==> 4. Comprobando que la llave y el certificado hacen pareja"
HASH_CRT=$(openssl x509 -in "$CRT" -noout -pubkey | openssl sha256)
HASH_KEY=$(openssl pkey -in "$KEY" -pubout | openssl sha256)
if [ "$HASH_CRT" = "$HASH_KEY" ]; then
  echo "OK: la llave publica coincide"
else
  echo "ERROR: la llave y el certificado no coinciden" >&2
  exit 1
fi

echo "==> 5. Verificando la firma (autofirmado: emisor = sujeto)"
openssl verify -CAfile "$CRT" "$CRT"

echo
echo "Listo:"
echo "  Llave privada: $KEY"
echo "  Certificado:   $CRT"
