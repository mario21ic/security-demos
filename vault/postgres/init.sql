-- Se ejecuta una sola vez, como superusuario, al crear la base "tienda".

CREATE TABLE productos (
    id      serial PRIMARY KEY,
    nombre  text    NOT NULL,
    precio  numeric NOT NULL
);

INSERT INTO productos (nombre, precio) VALUES
    ('Nitrokey HSM 2', 99.00),
    ('YubiKey 5 NFC', 55.00),
    ('Zymkey 4i', 45.00);

-- Roles "plantilla" sin login. Guardan los permisos; los usuarios dinámicos
-- que crea Vault solo se hacen miembros de uno de ellos.
CREATE ROLE app_readonly NOLOGIN;
CREATE ROLE app_readwrite NOLOGIN;

GRANT SELECT ON productos TO app_readonly;
GRANT SELECT, INSERT, UPDATE, DELETE ON productos TO app_readwrite;
GRANT USAGE ON SEQUENCE productos_id_seq TO app_readwrite;

-- Cuenta que usa Vault para administrar usuarios. No es superusuario:
-- solo puede crear y borrar roles, repartir las dos plantillas y cerrar
-- sesiones (para cortar conexiones al revocar).
CREATE ROLE vault_admin LOGIN CREATEROLE PASSWORD 'vault-admin-pass';
GRANT app_readonly, app_readwrite TO vault_admin WITH ADMIN OPTION;
GRANT pg_signal_backend TO vault_admin;
