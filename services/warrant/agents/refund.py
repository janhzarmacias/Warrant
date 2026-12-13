"""Único agente con efectos. Valida su token y solo habla con el Gateway."""

from __future__ import annotations

from decimal import Decimal

from ..domain import GatewayResult
from ..errors import AttenuationError, AuthError
from ..identity import TokenVerifier
from ..integrations.gateway import ActionGateway
from .base import REFUND


class RefundAgent:
    def __init__(self, gateway: ActionGateway, verifier: TokenVerifier) -> None:
        self.gateway = gateway
        self.verifier = verifier

    def run(self, token: str, order_id: str, amount: Decimal, risk: str, operation_key: str) -> GatewayResult:
        grant = self.verifier.verify(token, REFUND.audience)
        grant.require("reembolso:emitir")
        if grant.order_id != order_id:
            raise AuthError("el token no cubre este pedido")
        if grant.max_amount is None or amount > grant.max_amount:
            raise AttenuationError("el monto supera el tope delegado")
        return self.gateway.refund(order_id=order_id, amount=amount, risk=risk,
                                   operation_key=operation_key, on_behalf_of=grant.subject,
                                   delegated_token=token)
