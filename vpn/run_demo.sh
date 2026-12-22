#!/usr/bin/env bash
# Levanta el laboratorio y recorre los casos: sin VPN, con VPN, tráfico cifrado,
# intruso sin llave registrada y revocación del cliente.
# El entorno se queda levantado para seguir probando a mano.
set -euo pipefail
cd "$(dirname "$0")"

INTRANET="http://10.50.0.10:8080/"
FALLOS=0

en() { local svc="$1"; shift; docker compose exec -T "$svc" "$@"; }
titulo() { printf '\n\033[1m== %s ==\033[0m\n' "$*"; }
# espera <ok|falla> <descripción> <comando...>
espera() {
  local esperado="$1" desc="$2" resultado=ok; shift 2
  "$@" >/tmp/vpn-demo.out 2>&1 || resultado=falla
  if [ "$resultado" = "$esperado" ]; then
    echo "  [OK]    $desc"
  else
    echo "  [ERROR] $desc (se esperaba: $esperado)"; FALLOS=$((FALLOS + 1))
  fi
  sed 's/^/          /' /tmp/vpn-demo.out | head -n 6
}

docker compose up -d --build --wait servidor intranet cliente intruso

# Por si la demo ya se había corrido: volver al estado inicial.
en cliente wg-quick down wg0 >/dev/null 2>&1 || true
en intruso wg-quick down wg0 >/dev/null 2>&1 || true
CLIENTE_PUB=$(en servidor cat /etc/wireguard/cliente.pub)
en servidor bash -c 'wg syncconf wg0 <(wg-quick strip wg0)'

titulo "1. Sin VPN: la red privada no es alcanzable desde Internet"
espera falla "cliente -> intranet (10.50.0.10)" \
  en cliente curl -sS --max-time 3 "$INTRANET"

titulo "2. Con VPN: el cliente levanta wg0 y entra a la red privada"
en cliente wg-quick up wg0 2>&1 | grep '^\[' | sed 's/^/          /'
espera ok "ping al servidor por dentro del túnel (10.8.0.1)" \
  en cliente ping -c 2 -W 2 -q 10.8.0.1
espera ok "cliente -> intranet (10.50.0.10)" \
  en cliente curl -sS --max-time 5 "$INTRANET"
echo "  Estado en el servidor:"
en servidor wg show wg0 | grep -v -e 'private key' -e 'preshared key' | sed 's/^/          /'

titulo "3. Qué ve alguien que escucha en Internet"
en servidor /demo/capturar.sh 172.30.0.10 4 SOLO-INTRANET >/tmp/vpn-demo.fuera &
en servidor /demo/capturar.sh 10.8.0.1 4 SOLO-INTRANET >/tmp/vpn-demo.dentro &
sleep 1.5
en cliente curl -sS --max-time 5 "$INTRANET" >/dev/null
wait
echo "  Fuera del túnel (interfaz pública del servidor): solo UDP ilegible"
sed 's/^/    /' /tmp/vpn-demo.fuera
echo "  Dentro del túnel (wg0): el HTTP en claro"
sed 's/^/    /' /tmp/vpn-demo.dentro
espera ok "el texto de la intranet no aparece en la captura de fuera" \
  grep -q 'aparece 0 veces' /tmp/vpn-demo.fuera
espera falla "y sí aparece en la captura de dentro" \
  grep -q 'aparece 0 veces' /tmp/vpn-demo.dentro

titulo "4. Intruso: conoce IP, puerto y llave pública del servidor, pero su llave no está registrada"
en intruso wg-quick up wg0 >/dev/null 2>&1
espera falla "ping al servidor por el túnel" \
  en intruso ping -c 2 -W 2 -q 10.8.0.1
espera falla "intruso -> intranet" \
  en intruso curl -sS --max-time 3 "$INTRANET"
echo "  Handshakes completados por el intruso (0 = nunca):"
en intruso wg show wg0 latest-handshakes | sed 's/^/          /'
en intruso wg-quick down wg0 >/dev/null 2>&1

titulo "5. Revocación: el servidor borra la llave pública del cliente"
en servidor wg set wg0 peer "$CLIENTE_PUB" remove
espera falla "cliente -> intranet después de revocar" \
  en cliente curl -sS --max-time 3 "$INTRANET"
# Se restaura el peer desde wg0.conf para dejar el laboratorio utilizable.
en servidor bash -c 'wg syncconf wg0 <(wg-quick strip wg0)'
# El cliente tarda unos segundos en notar el silencio y negociar llaves nuevas.
espera ok "cliente -> intranet después de volver a autorizarlo" \
  en cliente curl -s --max-time 3 --retry 10 --retry-delay 1 --retry-all-errors "$INTRANET"

echo
if [ "$FALLOS" -gt 0 ]; then
  echo "$FALLOS comprobaciones no dieron el resultado esperado." >&2
  exit 1
fi
echo "Todo como se esperaba. El entorno sigue levantado con la VPN del cliente activa."
echo "Para apagarlo y borrar las llaves: docker compose down -v"
