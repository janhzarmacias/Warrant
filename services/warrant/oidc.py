"""Personas autenticadas por Keycloak. Su token se intercambia por uno de Warrant (RFC 8693, ADR 005)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import jwt

from .errors import AuthError


@dataclass(frozen=True)
class Person:
    subject: str
    customer_id: str | None
    roles: frozenset[str]
    expires_at: int


class KeycloakVerifier:
    def __init__(self, issuer: str, jwks_url: str = "", audience: str = "warrant-api",
                 key_for: Callable[[str], object] | None = None) -> None:
        self.issuer, self.audience = issuer, audience
        if key_for is None:
            client = jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=300, timeout=5)

            def key_for(token):
                return client.get_signing_key_from_jwt(token).key
        self._key_for = key_for

    def verify(self, token: str) -> Person:
        try:
            claims = jwt.decode(
                token, self._key_for(token), algorithms=["RS256"], audience=self.audience,
                issuer=self.issuer, leeway=5, options={"require": ["sub", "exp", "iss", "aud"]})
        except jwt.PyJWTError as exc:
            raise AuthError("token de Keycloak no válido") from exc
        roles = claims.get("roles")
        return Person(subject=str(claims["sub"]), customer_id=claims.get("customer_id"),
                      roles=frozenset(roles if isinstance(roles, list) else []), expires_at=int(claims["exp"]))
