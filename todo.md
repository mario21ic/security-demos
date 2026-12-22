# TODO: demos pendientes

El repo ya cubre JWT, OAuth2, certificados, GPG y hardware criptográfico
(Nitrokey, SoftHSM, Zymkey). Estas demos lo complementarían.

## Certificados e identidad

- [x] 1. mTLS entre dos servicios en Python, con una CA propia (ver [`mtls/`](mtls/))
- [x] 2. Login con OpenID Connect usando Keycloak (ver [`oidc-keycloak/`](oidc-keycloak/))
- [x] 3. Passkeys (WebAuthn), que también funcionaría con la Nitrokey (ver [`passkeys/`](passkeys/))
- [x] 4. Segundo factor con TOTP (ver [`totp/`](totp/))

## Secretos y cifrado

- [x] 5. HashiCorp Vault con credenciales dinámicas
- [ ] 6. Secretos cifrados en Git con SOPS y age
- [x] 7. Hash de contraseñas con Argon2 frente a MD5 (ver [`hashing/`](hashing/))

## Seguridad de aplicaciones

- [ ] 8. Inyección SQL, XSS y SSRF: versión vulnerable y corregida
- [x] 9. Rate limiting contra fuerza bruta (ver [`rate-limiting/`](rate-limiting/))

## Contenedores y CI

- [x] 10. Escaneo de imágenes con Trivy (ver [`trivy/`](trivy/))
- [x] 11. Firma de imágenes con Cosign y SBOM (ver [`cosign-sbom/`](cosign-sbom/))
- [x] 12. Detección de secretos con Gitleaks en pre-commit (ver [`gitleaks/`](gitleaks/))

## Por completar

- [x] 13. VPN con WireGuard (ver [`vpn/`](vpn/))
- [x] 14. TPM 2.0 con `tpm2-tools`, también con un TPM emulado por swtpm (ver [`tpm2/`](tpm2/)). Pendiente: sellar una llave

## Orden sugerido

Primero mTLS, porque une lo que ya hay de certificados y microservicios.
Después Vault y WireGuard.
