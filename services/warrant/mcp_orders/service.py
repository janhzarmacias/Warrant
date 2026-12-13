"""Consultas de pedidos limitadas al sujeto del token. La usan el servidor MCP y las pruebas."""

from __future__ import annotations

from ..errors import NotFound
from ..identity import Grant, TokenVerifier
from ..store import Store

AUDIENCE = "mcp-orders"


class OrderService:
    def __init__(self, store: Store, verifier: TokenVerifier) -> None:
        self.store = store
        self.verifier = verifier

    def _grant(self, token: str, scope: str) -> Grant:
        grant = self.verifier.verify(token, AUDIENCE)
        grant.require(scope)
        return grant

    def get_order(self, token: str, order_id: str) -> dict:
        grant = self._grant(token, "pedidos:leer")
        if grant.order_id is not None and grant.order_id != order_id:
            raise NotFound("pedido no encontrado")
        return self.store.get_order(grant.subject, order_id).model_dump(mode="json")

    def list_orders(self, token: str) -> list[dict]:
        grant = self._grant(token, "pedidos:leer")
        found = self.store.list_orders(grant.subject)
        return [o.model_dump(mode="json") for o in found if grant.order_id in (None, o.id)]

    def list_prior_claims(self, token: str, exclude_case: str = "") -> list[dict]:
        grant = self._grant(token, "reclamos:leer")
        claims = self.store.prior_claims(grant.subject, exclude_case or None)
        return [c.model_dump(mode="json") for c in claims]
