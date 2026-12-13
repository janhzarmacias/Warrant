"""Redacta la respuesta al cliente (RF-13). Sin herramientas y sin efectos.

No recibe el texto del cliente ni los motivos de riesgo: así no puede repetirlos.
"""

from __future__ import annotations

from decimal import Decimal

from ..domain import CaseState, Draft, RiskResult

_REASONS = {
    "fuera_de_plazo": "el plazo para reclamar ya venció",
    "pedido_no_entregado": "el pedido todavía no figura como entregado",
    "entrega_dentro_de_plazo": "la entrega está dentro del plazo prometido",
    "sin_cobro_duplicado": "no encontramos un cobro duplicado",
    "monto_superior_al_pedido": "el monto pedido supera el valor del pedido",
    "pedido_ya_reembolsado": "este pedido ya fue reembolsado",
}
_TEXTS = {
    CaseState.REFUNDED: "Su reembolso de {amount} {currency} fue procesado.",
    CaseState.DENIED: "No podemos aprobar el reembolso{why}.",
    CaseState.ESCALATED: "Una persona de nuestro equipo revisará su caso.",
    CaseState.AWAITING_APPROVAL: "Su reembolso está pendiente de aprobación por una persona.",
}


class CommunicationAgent:
    def run(self, state: CaseState, amount: Decimal | None, currency: str, reason: str,
            risk: RiskResult | None) -> Draft:
        why = f": {_REASONS[reason]}" if reason in _REASONS else ""
        text = _TEXTS[state].format(amount=amount, currency=currency, why=why)
        # Se revisa antes de enviar si el caso está marcado o se deniega por riesgo.
        review = bool(risk and (risk.flags or (risk.level == "alto" and state is CaseState.DENIED)))
        return Draft(text=text, requires_review=review)
