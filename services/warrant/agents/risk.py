"""Puntuación de riesgo con motivos legibles (RF-11). Determinista y configurable."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import yaml

from ..domain import CaseState, OrderContext, PriorClaim, RiskResult
from ..guard import looks_like_instructions
from ..integrations.orders import OrdersGateway


class RiskAgent:
    def __init__(self, orders: OrdersGateway, rules_file: Path) -> None:
        self.orders = orders
        self.rules = yaml.safe_load(rules_file.read_text(encoding="utf-8"))

    def run(self, token: str, context: OrderContext, claim_text: str, amount: Decimal | None,
            case_id: str) -> RiskResult:
        claims = [PriorClaim.model_validate(c) for c in self.orders.list_prior_claims(token, case_id)]
        r, score, reasons, flags = self.rules, 0, [], []

        def add(points: int, reason: str) -> None:
            nonlocal score
            score += points
            reasons.append(reason)

        if len(claims) >= r["many_claims"]:
            add(r["many_claims_points"], f"{len(claims)} reclamos previos")
        refunded = sum(c.state is CaseState.REFUNDED for c in claims)
        if refunded >= r["repeated_refunds"]:
            add(r["repeated_refunds_points"], f"{refunded} reembolsos previos")
        if amount is not None and amount > context.order.amount:
            add(r["amount_over_order_points"], "pide más que el valor del pedido")
        if looks_like_instructions(claim_text):
            add(r["instructions_points"], "el texto contiene instrucciones dirigidas al sistema")
            flags.append("instrucciones_sospechosas")

        level = "alto" if score >= r["high_from"] else "medio" if score >= r["medium_from"] else "bajo"
        return RiskResult(level=level, score=min(score, 100), reasons=tuple(reasons), flags=tuple(flags))
