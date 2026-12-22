#!/bin/sh
# Configura Vault para la demo. Lo ejecuta el servicio "vault-init".
# Es idempotente: se puede volver a lanzar con "docker compose up vault-init".
set -eu

echo "==> Motor de secretos de base de datos"
vault secrets list | grep -q '^database/' || vault secrets enable database

# Vault se conecta a PostgreSQL con la cuenta vault_admin (ver postgres/init.sql).
vault write database/config/tienda \
    plugin_name=postgresql-database-plugin \
    allowed_roles="readonly,readwrite,efimero" \
    connection_url="postgresql://{{username}}:{{password}}@postgres:5432/tienda?sslmode=disable" \
    username="vault_admin" \
    password="vault-admin-pass" \
    password_authentication="scram-sha-256"

# Al revocar: cerrar las sesiones abiertas del usuario y borrarlo.
REVOCATION="SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = '{{name}}'; DROP ROLE IF EXISTS \"{{name}}\";"

echo "==> Roles de Vault (plantillas de usuarios dinámicos)"
vault write database/roles/readonly \
    db_name=tienda \
    creation_statements="CREATE ROLE \"{{name}}\" WITH LOGIN PASSWORD '{{password}}' VALID UNTIL '{{expiration}}' IN ROLE app_readonly;" \
    revocation_statements="$REVOCATION" \
    default_ttl=1m \
    max_ttl=5m

vault write database/roles/readwrite \
    db_name=tienda \
    creation_statements="CREATE ROLE \"{{name}}\" WITH LOGIN PASSWORD '{{password}}' VALID UNTIL '{{expiration}}' IN ROLE app_readwrite;" \
    revocation_statements="$REVOCATION" \
    default_ttl=1m \
    max_ttl=5m

# Igual que readonly, pero con una vida de 10 segundos para ver la expiración.
vault write database/roles/efimero \
    db_name=tienda \
    creation_statements="CREATE ROLE \"{{name}}\" WITH LOGIN PASSWORD '{{password}}' VALID UNTIL '{{expiration}}' IN ROLE app_readonly;" \
    revocation_statements="$REVOCATION" \
    default_ttl=10s \
    max_ttl=10s

echo "==> Política y AppRole para la aplicación"
vault policy write app /setup/app-policy.hcl

vault auth list | grep -q '^approle/' || vault auth enable approle

vault write auth/approle/role/app \
    token_policies=app \
    token_ttl=10m \
    token_max_ttl=30m

# role_id y secret_id fijos para que la demo sea reproducible.
# En la vida real el secret_id lo genera Vault y se entrega a la app
# por un canal seguro (por ejemplo, envuelto con response wrapping).
vault write auth/approle/role/app/role-id role_id="$APP_ROLE_ID"
vault write auth/approle/role/app/custom-secret-id secret_id="$APP_SECRET_ID" >/dev/null 2>&1 \
    || echo "    (el secret_id ya existía)"

echo "==> Vault listo"
