#!/usr/bin/env bash
# Crea la PKI de la demo con OpenSSL (si ya existe, la reemplaza):
#
#   certs/ca.crt            CA propia. Es lo ÚNICO en lo que confían los servicios.
#   certs/inventory.*       Certificado de SERVIDOR de inventory_service.py
#   certs/orders.*          Certificado de CLIENTE de orders_service.py (autorizado)
#   certs/billing.*         Certificado de CLIENTE válido, pero de un servicio no autorizado
#   certs/rogue/*           Otra CA (la del atacante) con certificados que imitan los nombres
#
# Uso: ./generar_certs.sh [dias]
set -euo pipefail
cd "$(dirname "$0")"

DIAS="${1:-30}"
DOMINIO="demo.internal"
SALIDA="certs"

mkdir -p "$SALIDA/rogue"

nueva_llave() {
  openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out "$1" 2>/dev/null
  chmod 600 "$1"
}

# crear_ca <directorio> <nombre>
crear_ca() {
  nueva_llave "$1/ca.key"
  openssl req -x509 -new -key "$1/ca.key" -sha256 -days "$DIAS" \
    -subj "/O=Security Demos/CN=$2" \
    -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -out "$1/ca.crt"
}

# emitir <directorio de la CA> <nombre> <serverAuth|clientAuth> <subjectAltName>
emitir() {
  local dir="$1" nombre="$2" uso="$3" san="$4"
  nueva_llave "$dir/$nombre.key"
  # El servicio pide el certificado (CSR) y la CA lo firma. La CA decide las
  # extensiones: no es CA, para qué sirve y qué nombres cubre.
  openssl req -new -key "$dir/$nombre.key" -subj "/O=Security Demos/CN=$nombre.$DOMINIO" |
    openssl x509 -req -sha256 -days "$DIAS" \
      -CA "$dir/ca.crt" -CAkey "$dir/ca.key" -CAcreateserial \
      -extfile <(printf '%s\n' \
        "basicConstraints=critical,CA:FALSE" \
        "keyUsage=critical,digitalSignature" \
        "extendedKeyUsage=$uso" \
        "subjectAltName=$san" \
        "subjectKeyIdentifier=hash" \
        "authorityKeyIdentifier=keyid") \
      -out "$dir/$nombre.crt" 2>/dev/null
}

echo "==> 1. CA propia de la demo"
crear_ca "$SALIDA" "Demo mTLS CA"

echo "==> 2. Certificado de servidor para inventory (firmado por la CA)"
emitir "$SALIDA" inventory serverAuth "DNS:inventory.$DOMINIO,DNS:localhost,IP:127.0.0.1"

echo "==> 3. Certificados de cliente para orders y billing (firmados por la CA)"
emitir "$SALIDA" orders clientAuth "DNS:orders.$DOMINIO"
emitir "$SALIDA" billing clientAuth "DNS:billing.$DOMINIO"

echo "==> 4. CA del atacante, con certificados que copian los mismos nombres"
crear_ca "$SALIDA/rogue" "CA del atacante"
emitir "$SALIDA/rogue" inventory serverAuth "DNS:inventory.$DOMINIO,DNS:localhost,IP:127.0.0.1"
emitir "$SALIDA/rogue" orders clientAuth "DNS:orders.$DOMINIO"

echo "==> 5. Verificando las cadenas"
openssl verify -CAfile "$SALIDA/ca.crt" \
  "$SALIDA/inventory.crt" "$SALIDA/orders.crt" "$SALIDA/billing.crt"
if openssl verify -CAfile "$SALIDA/ca.crt" "$SALIDA/rogue/orders.crt" >/dev/null 2>&1; then
  echo "ERROR: el certificado del atacante no debería validar contra la CA" >&2
  exit 1
fi
echo "OK: certs/rogue/orders.crt NO valida contra la CA de la demo"

echo "==> 6. Certificado de cliente de orders"
openssl x509 -in "$SALIDA/orders.crt" -noout -subject -issuer -dates \
  -ext subjectAltName,extendedKeyUsage

echo
echo "Listo: certificados en $SALIDA/ (válidos $DIAS días)"
