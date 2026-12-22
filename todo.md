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
- [x] 6. Secretos cifrados en Git con SOPS y age (ver [`sops-age/`](sops-age/))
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

## Nuevas ideas

Demos propuestas después de completar la lista original. Siguen el mismo
formato: una carpeta por demo, con README y un script que la ejecuta.

### Certificados e identidad

- [ ] 15. CA privada con `step-ca`: emisión y renovación automática de certificados por ACME
- [ ] 16. Revocación de certificados con CRL y OCSP en OpenSSL, sobre la CA de [`mtls/`](mtls/)
- [ ] 17. Certificados SSH de corta duración firmados por una CA SSH, en lugar de repartir `authorized_keys`
- [ ] 18. Proxy de autenticación (`oauth2-proxy`) delante de una app sin login, usando el Keycloak de [`oidc-keycloak/`](oidc-keycloak/)
- [x] 19. Identidad de workloads con SPIFFE/SPIRE: certificados SVID rotados sin intervención (ver [`spiffe-spire/`](spiffe-spire/))

### Autorización

- [ ] 20. Autorización como código con Open Policy Agent (Rego) delante de un servicio en Python
- [ ] 21. Control de acceso roto (IDOR/BOLA) en una API: versión vulnerable y corregida

### Secretos y cifrado

- [ ] 22. Sellar una llave en el TPM atada a los PCR, y ver que no se abre si cambia el arranque (completa el punto 14)
- [ ] 23. Cifrado autenticado con AES-GCM frente a AES-ECB, y qué pasa al reutilizar un nonce
- [ ] 24. Cifrado en sobre (envelope encryption) con el motor Transit de Vault, incluida la rotación de llaves
- [ ] 25. Disco cifrado con LUKS sobre un archivo de loopback, con desbloqueo por TPM (`systemd-cryptenroll`)
- [ ] 26. Firma de commits y tags en Git con llaves GPG y SSH, y verificación en CI

### Seguridad de aplicaciones

- [ ] 27. CSRF y cookies `SameSite`: ataque desde otro origen y sus defensas
- [ ] 28. Cabeceras de seguridad (CSP, HSTS, `X-Frame-Options`) frente a XSS y clickjacking
- [ ] 29. Deserialización insegura con `pickle` y path traversal: versión vulnerable y corregida
- [ ] 30. WAF con ModSecurity y el OWASP Core Rule Set delante de la app vulnerable del punto 8
- [ ] 31. Escaneo dinámico (DAST) con OWASP ZAP contra la app vulnerable del punto 8

### Contenedores y CI

- [ ] 32. Endurecer un contenedor: usuario sin root, capabilities mínimas, sistema de archivos de solo lectura y seccomp
- [ ] 33. Análisis estático con Semgrep y auditoría de dependencias con `pip-audit` u OSV-Scanner
- [ ] 34. Política de admisión en Kubernetes (kind + Kyverno) que rechaza imágenes sin la firma de [`cosign-sbom/`](cosign-sbom/)
- [ ] 35. Endurecer GitHub Actions: acciones fijadas por SHA, permisos mínimos del `GITHUB_TOKEN` y revisión con `zizmor`
- [ ] 36. Detección en tiempo de ejecución con Falco: alertar por una shell dentro de un contenedor

### Red y detección

- [ ] 37. Endurecer TLS en Nginx y auditarlo con `testssl.sh`
- [ ] 38. Endurecer SSH y bloquear fuerza bruta con fail2ban
- [ ] 39. Registro de auditoría a prueba de manipulación, con entradas encadenadas por hash y firmadas
- [ ] 40. Canary tokens: credenciales señuelo que avisan cuando alguien las usa

## Orden sugerido

Primero mTLS, porque une lo que ya hay de certificados y microservicios.
Después Vault y WireGuard.
