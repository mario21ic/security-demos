"""Piezas OAuth2 compartidas por los microservicios de la demo.

* ResourceProtector: lado "resource server". Valida el access token JWT
  usando la clave pública que el servidor de autorización expone en su JWKS.
* ServiceTokenClient: lado "cliente". Pide tokens con client_credentials y
  los cachea hasta poco antes de que caduquen.
"""

import functools
import time

import jwt
import requests
from flask import g, jsonify, request


class ResourceProtector:
    def __init__(self, issuer: str, jwks_url: str, audience: str):
        self.issuer = issuer
        self.audience = audience
        # Descarga y cachea las claves públicas; si aparece un "kid" nuevo
        # (rotación de claves) vuelve a consultar el JWKS.
        self._jwks = jwt.PyJWKClient(jwks_url, cache_keys=True)

    def _unauthorized(self, description: str):
        resp = jsonify(error="invalid_token", error_description=description)
        resp.status_code = 401
        resp.headers["WWW-Authenticate"] = (
            f'Bearer error="invalid_token", error_description="{description}"'
        )
        return resp

    def _forbidden(self, scope: str):
        resp = jsonify(error="insufficient_scope", error_description=f"Se requiere el scope {scope}")
        resp.status_code = 403
        resp.headers["WWW-Authenticate"] = f'Bearer error="insufficient_scope", scope="{scope}"'
        return resp

    def validate(self, token: str) -> dict:
        signing_key = self._jwks.get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],  # lista fija: nunca fiarse del "alg" del token
            issuer=self.issuer,
            audience=self.audience,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )

    def require_scope(self, scope: str):
        """Decorador: exige un Bearer token válido que incluya `scope`."""

        def decorator(view):
            @functools.wraps(view)
            def wrapper(*args, **kwargs):
                header = request.headers.get("Authorization", "")
                scheme, _, token = header.partition(" ")
                if scheme.lower() != "bearer" or not token:
                    return self._unauthorized("Falta el Bearer token")
                try:
                    claims = self.validate(token.strip())
                except jwt.ExpiredSignatureError:
                    return self._unauthorized("Token caducado")
                except jwt.InvalidAudienceError:
                    return self._unauthorized("Token emitido para otra API")
                except jwt.PyJWTError:
                    # Firma incorrecta, issuer distinto, formato inválido, kid desconocido...
                    return self._unauthorized("Token inválido")
                if scope not in claims.get("scope", "").split():
                    return self._forbidden(scope)
                g.token = claims
                return view(*args, **kwargs)

            return wrapper

        return decorator


class ServiceTokenClient:
    """Obtiene tokens con el grant client_credentials."""

    def __init__(self, token_url: str, client_id: str, client_secret: str, scope: str):
        self.token_url = token_url
        self.client_id = client_id
        self.client_secret = client_secret
        self.scope = scope
        self._token = None
        self._expires_at = 0.0

    def get_token(self) -> str:
        if self._token and time.time() < self._expires_at - 30:
            return self._token
        resp = requests.post(
            self.token_url,
            data={"grant_type": "client_credentials", "scope": self.scope},
            auth=(self.client_id, self.client_secret),
            timeout=5,
        )
        resp.raise_for_status()
        body = resp.json()
        self._token = body["access_token"]
        self._expires_at = time.time() + body["expires_in"]
        return self._token
