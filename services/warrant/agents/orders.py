from __future__ import annotations

from ..domain import Order, OrderContext, PriorClaim
from ..integrations.orders import OrdersGateway


class OrdersAgent:
    def __init__(self, orders: OrdersGateway) -> None:
        self.orders = orders

    def run(self, token: str, order_id: str, case_id: str) -> OrderContext:
        order = Order.model_validate(self.orders.get_order(token, order_id))
        claims = self.orders.list_prior_claims(token, case_id)
        return OrderContext(order=order, prior_claims=tuple(PriorClaim.model_validate(c) for c in claims))
