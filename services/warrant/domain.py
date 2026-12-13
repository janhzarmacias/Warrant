"""Contratos entre componentes. Toda salida de un agente se valida contra estos modelos."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Category(StrEnum):
    DAMAGED = "producto_danado"
    LATE = "entrega_tardia"
    DUPLICATE = "cobro_duplicado"
    OTHER = "otro"


class CaseState(StrEnum):
    RECEIVED = "recibido"
    TRIAGED = "clasificado"
    ORDER_FETCHED = "pedido_consultado"
    POLICY_CHECKED = "politica_consultada"
    DECIDED = "decidido"
    AWAITING_APPROVAL = "esperando_aprobacion"
    REFUNDED = "cerrado_reembolsado"
    DENIED = "cerrado_denegado"
    ESCALATED = "escalado"
    REVOKED = "revocado"


TERMINAL_STATES = frozenset({CaseState.REFUNDED, CaseState.DENIED, CaseState.ESCALATED, CaseState.REVOKED})

_S = CaseState
TRANSITIONS: dict[CaseState, frozenset[CaseState]] = {
    _S.RECEIVED: frozenset({_S.TRIAGED, _S.ESCALATED}),
    _S.TRIAGED: frozenset({_S.ORDER_FETCHED, _S.ESCALATED}),
    _S.ORDER_FETCHED: frozenset({_S.POLICY_CHECKED, _S.ESCALATED}),
    _S.POLICY_CHECKED: frozenset({_S.DECIDED, _S.ESCALATED}),
    _S.DECIDED: frozenset({_S.AWAITING_APPROVAL, _S.REFUNDED, _S.DENIED, _S.ESCALATED}),
    _S.AWAITING_APPROVAL: frozenset({_S.REFUNDED, _S.DENIED, _S.ESCALATED}),
    _S.REFUNDED: frozenset(),
    _S.DENIED: frozenset(),
    _S.ESCALATED: frozenset(),
    _S.REVOKED: frozenset(),
}
# Un operador puede revocar cualquier caso que siga abierto (RF-18).
TRANSITIONS = {s: (t | {_S.REVOKED} if t else t) for s, t in TRANSITIONS.items()}


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ClaimRequest(Contract):
    order_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    text: str = Field(min_length=1, max_length=4000)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2)


class Order(Contract):
    id: str
    customer_id: str
    items: str
    amount: Decimal
    status: str  # entregado | en_camino | cancelado
    ordered_on: date
    promised_on: date
    delivered_on: date | None = None
    charges: int = 1


class PriorClaim(Contract):
    case_id: str
    order_id: str
    state: CaseState


class TriageResult(Contract):
    category: Category
    route: str  # reembolso | persona
    confirmed: bool = True  # False: una sola señal; no se paga sin una persona


class OrderContext(Contract):
    order: Order
    prior_claims: tuple[PriorClaim, ...] = ()


class Citation(Contract):
    doc_id: str
    title: str
    section: str = ""


class KnowledgeAnswer(Contract):
    abstained: bool
    answer: str = ""
    citations: tuple[Citation, ...] = ()


class RiskResult(Contract):
    level: str  # bajo | medio | alto
    score: int = Field(ge=0, le=100)
    reasons: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()


class Draft(Contract):
    text: str = Field(min_length=1, max_length=600)
    requires_review: bool = False


class Outcome(StrEnum):
    AUTO = "automatico"
    APPROVAL = "aprobacion_humana"
    DENY = "denegado"
    ESCALATE = "escalado"


class Decision(Contract):
    outcome: Outcome
    amount: Decimal
    reasons: tuple[str, ...]
    policy_id: str
    policy_version: str
    citations: tuple[Citation, ...] = ()


class GatewayStatus(StrEnum):
    EXECUTED = "ejecutado"
    APPROVAL_REQUIRED = "requiere_aprobacion"
    PENDING = "pendiente"
    DENIED = "denegado"
    RATE_LIMITED = "limite_de_frecuencia"


class GatewayResult(Contract):
    status: GatewayStatus
    reason: str = ""
    approval_id: str | None = None
    retry_after: float = 0
