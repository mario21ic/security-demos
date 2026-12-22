#!/usr/bin/env bash
# Genera un par de llaves por participante y escribe cada wg0.conf en su volumen.
# Cada contenedor solo recibe SU llave privada y las llaves PÚBLICAS de sus peers.
set -euo pipefail
umask 077

if [ -f /out/servidor/wg0.conf ]; then
  echo "La configuración ya existe; no se regenera (docker compose down -v para empezar de cero)."
  exit 0
fi

servidor_priv=$(wg genkey); servidor_pub=$(echo "$servidor_priv" | wg pubkey)
cliente_priv=$(wg genkey);  cliente_pub=$(echo "$cliente_priv" | wg pubkey)
intruso_priv=$(wg genkey);  intruso_pub=$(echo "$intruso_priv" | wg pubkey)
# Llave simétrica extra, opcional: protege el tráfico grabado hoy frente a un
# futuro ordenador cuántico que rompa Curve25519.
psk=$(wg genpsk)

cat > /out/servidor/wg0.conf <<CONF
[Interface]
Address = 10.8.0.1/24
ListenPort = 51820
PrivateKey = $servidor_priv
# Lo que sale del túnel hacia la red privada se enmascara con la IP del servidor,
# así la intranet no necesita una ruta de vuelta hacia 10.8.0.0/24.
PostUp = iptables -t nat -A POSTROUTING -s 10.8.0.0/24 -d 10.50.0.0/24 -j MASQUERADE
PostDown = iptables -t nat -D POSTROUTING -s 10.8.0.0/24 -d 10.50.0.0/24 -j MASQUERADE

[Peer]
# cliente
PublicKey = $cliente_pub
PresharedKey = $psk
# Dentro del túnel, este peer solo puede usar esta IP de origen.
AllowedIPs = 10.8.0.2/32
CONF

cat > /out/cliente/wg0.conf <<CONF
[Interface]
Address = 10.8.0.2/24
PrivateKey = $cliente_priv

[Peer]
# servidor
PublicKey = $servidor_pub
PresharedKey = $psk
Endpoint = 172.30.0.10:51820
# Túnel dividido: solo la VPN y la red privada van por wg0.
AllowedIPs = 10.8.0.0/24, 10.50.0.0/24
PersistentKeepalive = 25
CONF

# El intruso copia la configuración del cliente (IP incluida), pero con una
# llave propia que el servidor no conoce, y sin la llave precompartida.
cat > /out/intruso/wg0.conf <<CONF
[Interface]
Address = 10.8.0.2/24
PrivateKey = $intruso_priv

[Peer]
# servidor
PublicKey = $servidor_pub
Endpoint = 172.30.0.10:51820
AllowedIPs = 10.8.0.0/24, 10.50.0.0/24
CONF

echo "$cliente_pub" > /out/servidor/cliente.pub
echo "Llaves públicas generadas:"
echo "  servidor  $servidor_pub"
echo "  cliente   $cliente_pub"
echo "  intruso   $intruso_pub   (no registrada en el servidor)"
