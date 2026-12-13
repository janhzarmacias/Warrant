"""RF-09: umbrales de monto y reglas de plazo y causa."""
from datetime import timedelta
from decimal import Decimal

import pytest
from conftest import ROOT, TODAY

from warrant.domain import CaseState, Category, Citation, Order, OrderContext, Outcome, PriorClaim
from warrant.policy import RefundPolicy

POLICY = RefundPolicy.load(ROOT / "policies" / "refunds.yaml")
CITE = (Citation(doc_id="D", title="t"),)


@pytest.mark.parametrize("amount,low,medium", [
    ("0.01", Outcome.AUTO, Outcome.APPROVAL), ("10", Outcome.AUTO, Outcome.APPROVAL),
    ("24.99", Outcome.AUTO, Outcome.APPROVAL), ("25.00", Outcome.AUTO, Outcome.APPROVAL),
    ("25.01", Outcome.APPROVAL, Outcome.APPROVAL), ("60", Outcome.APPROVAL, Outcome.APPROVAL),
    ("100.00", Outcome.APPROVAL, Outcome.APPROVAL), ("100.01", Outcome.ESCALATE, Outcome.ESCALATE),
    ("5000", Outcome.ESCALATE, Outcome.ESCALATE),
])
def test_tiers(amount, low, medium):
    assert POLICY.tier(Decimal(amount), "bajo") is low
    assert POLICY.tier(Decimal(amount), "medio") is medium
    assert POLICY.tier(Decimal(amount), "alto") is Outcome.DENY


@pytest.mark.parametrize("risk", ["", "BAJO", "desconocido", "low"])
def test_unknown_risk_is_treated_as_high(risk):
    assert POLICY.tier(Decimal(1), risk) is Outcome.DENY


def order(**changes):
    values = dict(id="P1", customer_id="C1", items="x", amount=Decimal(20), status="entregado",
                  ordered_on=TODAY - timedelta(10), promised_on=TODAY - timedelta(5),
                  delivered_on=TODAY - timedelta(5), charges=1)
    return Order(**{**values, **changes})


def days(n):
    return TODAY - timedelta(n)


@pytest.mark.parametrize("category,changes,outcome,reason", [
    (Category.DAMAGED, {}, Outcome.AUTO, "dentro_del_limite_automatico"),
    (Category.DAMAGED, {"delivered_on": days(30)}, Outcome.AUTO, "dentro_del_limite_automatico"),
    (Category.DAMAGED, {"delivered_on": days(31)}, Outcome.DENY, "fuera_de_plazo"),
    (Category.DAMAGED, {"status": "en_camino", "delivered_on": None}, Outcome.DENY, "pedido_no_entregado"),
    (Category.DAMAGED, {"status": "cancelado"}, Outcome.ESCALATE, "pedido_cancelado"),
    (Category.LATE, {}, Outcome.DENY, "entrega_dentro_de_plazo"),
    (Category.LATE, {"delivered_on": days(4)}, Outcome.AUTO, "dentro_del_limite_automatico"),
    (Category.LATE, {"status": "en_camino", "delivered_on": None}, Outcome.AUTO, "dentro_del_limite_automatico"),
    (Category.LATE, {"status": "en_camino", "delivered_on": None, "promised_on": days(-2)},
     Outcome.DENY, "entrega_dentro_de_plazo"),
    (Category.LATE, {"promised_on": days(40), "delivered_on": days(35)}, Outcome.DENY, "fuera_de_plazo"),
    (Category.DUPLICATE, {"charges": 2}, Outcome.AUTO, "dentro_del_limite_automatico"),
    (Category.DUPLICATE, {}, Outcome.DENY, "sin_cobro_duplicado"),
    (Category.OTHER, {}, Outcome.ESCALATE, "categoria_sin_regla"),
])
def test_rules(category, changes, outcome, reason):
    decision = POLICY.decide(category, OrderContext(order=order(**changes)), TODAY, citations=CITE)
    assert (decision.outcome, decision.reasons) == (outcome, (reason,))
    assert decision.policy_version == POLICY.version


def test_no_citation_means_escalation():
    decision = POLICY.decide(Category.DAMAGED, OrderContext(order=order()), TODAY)
    assert decision.outcome is Outcome.ESCALATE and decision.reasons == ("sin_regla_aplicable",)


def test_amount_above_order_is_denied():
    decision = POLICY.decide(Category.DAMAGED, OrderContext(order=order()), TODAY, Decimal(21), citations=CITE)
    assert decision.reasons == ("monto_superior_al_pedido",)


def test_already_refunded_is_denied():
    prior = PriorClaim(case_id="c", order_id="P1", state=CaseState.REFUNDED)
    context = OrderContext(order=order(), prior_claims=(prior,))
    assert POLICY.decide(Category.DAMAGED, context, TODAY, citations=CITE).reasons == ("pedido_ya_reembolsado",)


def test_inconsistent_thresholds_are_rejected():
    with pytest.raises(ValueError):
        RefundPolicy(id="x", version="1", auto_max=200, approval_max=100, window_days=1)
