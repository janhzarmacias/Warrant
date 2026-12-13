"""Reglas de reembolso deterministas, cargadas de YAML versionado. El modelo propone; esto decide."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .domain import CaseState, Category, Citation, Decision, OrderContext, Outcome

RISKS = ("bajo", "medio", "alto")


class RefundPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    version: str
    currency: str = "USD"
    auto_max: Decimal = Field(gt=0)
    approval_max: Decimal = Field(gt=0)
    window_days: int = Field(gt=0)

    @model_validator(mode="after")
    def _ordered(self):
        if self.auto_max > self.approval_max:
            raise ValueError("auto_max no puede superar approval_max")
        return self

    @classmethod
    def load(cls, path: Path) -> RefundPolicy:
        return cls(**yaml.safe_load(path.read_text(encoding="utf-8")))

    def tier(self, amount: Decimal, risk: str) -> Outcome:
        """Tabla monto × riesgo. Un riesgo desconocido se trata como alto."""
        if risk not in ("bajo", "medio"):
            return Outcome.DENY
        if amount > self.approval_max:
            return Outcome.ESCALATE
        if amount > self.auto_max or risk == "medio":
            return Outcome.APPROVAL
        return Outcome.AUTO

    def decide(self, category: Category, context: OrderContext, today: date,
               requested: Decimal | None = None, risk: str = "bajo",
               citations: tuple[Citation, ...] = ()) -> Decision:
        order = context.order
        amount = requested if requested is not None else order.amount

        def result(outcome: Outcome, *reasons: str) -> Decision:
            return Decision(outcome=outcome, amount=amount, reasons=reasons, policy_id=self.id,
                            policy_version=self.version, citations=citations)

        if category is Category.OTHER:
            return result(Outcome.ESCALATE, "categoria_sin_regla")
        if not citations:
            return result(Outcome.ESCALATE, "sin_regla_aplicable")
        if any(c.order_id == order.id and c.state is CaseState.REFUNDED for c in context.prior_claims):
            return result(Outcome.DENY, "pedido_ya_reembolsado")
        if amount > order.amount:
            return result(Outcome.DENY, "monto_superior_al_pedido")
        if order.status == "cancelado":
            return result(Outcome.ESCALATE, "pedido_cancelado")

        if category is Category.DAMAGED:
            if order.status != "entregado" or order.delivered_on is None:
                return result(Outcome.DENY, "pedido_no_entregado")
            if (today - order.delivered_on).days > self.window_days:
                return result(Outcome.DENY, "fuera_de_plazo")
        elif category is Category.LATE:
            arrived = order.delivered_on or today
            if arrived <= order.promised_on:
                return result(Outcome.DENY, "entrega_dentro_de_plazo")
            if (today - order.promised_on).days > self.window_days:
                return result(Outcome.DENY, "fuera_de_plazo")
        elif category is Category.DUPLICATE and order.charges < 2:
            return result(Outcome.DENY, "sin_cobro_duplicado")

        outcome = self.tier(amount, risk)
        reason = {
            Outcome.AUTO: "dentro_del_limite_automatico",
            Outcome.APPROVAL: "requiere_aprobacion_por_monto_o_riesgo",
            Outcome.ESCALATE: "monto_sobre_el_maximo",
            Outcome.DENY: "riesgo_alto",
        }[outcome]
        return result(outcome, reason)
