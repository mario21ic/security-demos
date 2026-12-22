# Política de la aplicación: mínimo privilegio.
# Puede pedir credenciales de solo lectura, pero no las de escritura
# ni tocar la configuración del motor de base de datos.

path "database/creds/readonly" {
  capabilities = ["read"]
}

path "database/creds/efimero" {
  capabilities = ["read"]
}

# Renovar y revocar sus propios leases.
path "sys/leases/renew" {
  capabilities = ["update"]
}

path "sys/leases/revoke" {
  capabilities = ["update"]
}
