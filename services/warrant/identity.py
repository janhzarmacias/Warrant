"""Tokens delegados con la forma de RFC 8693 (`sub` + `act`) y atenuación obligatoria.

En 0.1 el emisor es local (RS256). En 0.2 lo reemplaza el intercambio de tokens de Keycloak;
los servicios solo dependen de los claims, no de quién los emite.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from .errors import AttenuationError, AuthError

ISSUER = "warrant-local"
MAX_DEPTH = 3


@dataclass(frozen=True)
class Grant:
    subject: str
    audience: str
    scopes: frozenset[str]
    actors: tuple[str, ...]  # del más antiguo al actual
    expires_at: int
    token_id: str
    max_amount: Decimal | None = None
    order_id: str | None = None

    @property
    def chain(self) -> list[str]:
        return [self.subject, *self.actors]

    def require(self, scope: str) -> None:
        if scope not in self.scopes:
            raise AuthError(f"falta el alcance {scope}")


def _nest(actors: tuple[str, ...]) -> dict | None:
    act = None
    for actor in actors:
        act = {"sub": actor, **({"act": act} if act else {})}
    return act


def _unnest(act: dict | None) -> tuple[str, ...]:
    actors: list[str] = []
    while act:
        actors.append(str(act["sub"]))
        act = act.get("act")
    return tuple(reversed(actors))


class TokenIssuer:
    def __init__(self, private_key: rsa.RSAPrivateKey | None = None, clock=time.time) -> None:
        self._key = private_key or rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.verifier = TokenVerifier(self._key.public_key(), clock)
        self._clock = clock

    @classmethod
    def from_file(cls, path: Path) -> TokenIssuer:
        """Carga la clave; si no existe la crea (nunca se versiona, ver .gitignore)."""
        if not path.exists():
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        return cls(serialization.load_pem_private_key(path.read_bytes(), password=None))

    def public_pem(self) -> bytes:
        return self._key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)

    def issue(self, subject: str, audience: str, scopes: set[str], ttl: int = 900,
              max_amount: Decimal | None = None, order_id: str | None = None) -> str:
        return self._sign(subject, audience, scopes, (), int(self._clock()) + ttl, max_amount, order_id)

    def delegate(self, parent: Grant, actor: str, audience: str, scopes: set[str], ttl: int = 120,
                 max_amount: Decimal | None = None, order_id: str | None = None,
                 allowed: frozenset[str] | None = None, groups: tuple[str, ...] = ()) -> str:
        """Nuevo token para `actor`. Alcance, monto, tiempo y pedido solo pueden reducirse.

        `allowed` es el alcance máximo del agente; pedir algo fuera de él o del padre se rechaza.
        """
        if len(parent.actors) >= MAX_DEPTH:
            raise AttenuationError("se supera la profundidad máxima de delegación")
        if not scopes <= parent.scopes:
            raise AttenuationError(f"alcance no delegado: {sorted(scopes - parent.scopes)}")
        if allowed is not None and not scopes <= allowed:
            raise AttenuationError(f"alcance fuera del máximo del agente: {sorted(scopes - allowed)}")
        if parent.max_amount is not None:
            if max_amount is None:
                max_amount = parent.max_amount
            elif max_amount > parent.max_amount:
                raise AttenuationError("el tope de monto no puede subir")
        if parent.order_id is not None:
            if order_id not in (None, parent.order_id):
                raise AttenuationError("el token está limitado a otro pedido")
            order_id = parent.order_id
        expires = min(int(self._clock()) + ttl, parent.expires_at)
        return self._sign(parent.subject, audience, scopes, (*parent.actors, actor), expires,
                          max_amount, order_id, groups)

    def _sign(self, subject, audience, scopes, actors, expires, max_amount, order_id, groups=()) -> str:
        claims = {
            "iss": ISSUER, "sub": subject, "aud": audience, "scope": " ".join(sorted(scopes)),
            "iat": int(self._clock()), "exp": expires, "jti": uuid.uuid4().hex,
        }
        if actors:
            claims["act"] = _nest(actors)
        if max_amount is not None:
            claims["max_amount"] = str(max_amount)
        if order_id is not None:
            claims["order_id"] = order_id
        if groups:  # rol con el que el agente consulta conocimiento (no se hereda)
            claims["groups"] = list(groups)
        return jwt.encode(claims, self._key, algorithm="RS256")


class TokenVerifier:
    """Solo necesita la clave pública: es lo único que reciben los servicios que no emiten."""

    def __init__(self, public_key, clock=time.time) -> None:
        self._key = public_key
        self._clock = clock

    @classmethod
    def from_pem(cls, pem: bytes) -> TokenVerifier:
        return cls(serialization.load_pem_public_key(pem))

    def verify(self, token: str, audience: str) -> Grant:
        try:
            claims = jwt.decode(
                token, self._key, algorithms=["RS256"], audience=audience, issuer=ISSUER,
                options={"require": ["sub", "aud", "exp", "iat", "iss", "jti"], "verify_exp": False,
                         "verify_iat": False},
            )
        except jwt.InvalidTokenError as exc:
            raise AuthError("token inválido") from exc
        if claims["exp"] <= self._clock():
            raise AuthError("token vencido")
        actors = _unnest(claims.get("act"))
        if len(actors) > MAX_DEPTH:
            raise AuthError("cadena de delegación demasiado larga")
        amount = claims.get("max_amount")
        return Grant(
            subject=claims["sub"], audience=audience, scopes=frozenset(claims.get("scope", "").split()),
            actors=actors, expires_at=claims["exp"], token_id=claims["jti"],
            max_amount=Decimal(amount) if amount is not None else None, order_id=claims.get("order_id"),
        )
