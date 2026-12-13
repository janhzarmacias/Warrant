"""RF-16 (presupuesto), RF-17 (métricas) y RF-18 (revocación)."""
from decimal import Decimal

import pytest
from conftest import World
from fastapi.testclient import TestClient
from test_approvals import VERIFIER, kc

from warrant.approvals import create_app
from warrant.budget import Budget
from warrant.domain import KnowledgeAnswer
from warrant.errors import Conflict, TransientError
from warrant.integrations.gateway import SimulatedGateway
from warrant.metrics import quantile, render


def budget(calls=20, cost="1", **prices):
    return Budget(version="t", max_calls=calls, max_cost_usd=Decimal(cost),
                  cost_per_call={k: Decimal(v) for k, v in prices.items()})


@pytest.mark.parametrize("limits,reached", [
    ({"calls": 1}, 0), ({"calls": 3}, 0), ({"calls": 4}, 0), ({"cost": "0.02", "politica": "0.03"}, 0),
    ({"calls": 5}, 1)])
def test_budget_stops_the_case(issuer, limits, reached):
    world = World(issuer=issuer, budget=budget(**limits))
    _, case_id = world.submit()
    assert len(world.gateway.executed) == reached
    assert world.case(case_id)["state"] == ("cerrado_reembolsado" if reached else "escalado")
    if not reached:
        assert any("presupuesto_excedido" in e["detail"] for e in world.audit.events(case_id))


def test_budget_before_paying_frees_the_order(issuer):
    world = World(issuer=issuer, budget=budget(calls=4))
    world.submit()
    assert world.store.get_operation("refund:PED-001-01")["status"] == "denegado"


def test_cost_and_retries_are_counted(issuer):
    world = World(issuer=issuer, budget=budget(politica="0.01", triage="0.001"))

    class Flaky:
        calls = 0

        def ask(self, *_):
            Flaky.calls += 1
            if Flaky.calls == 1:
                raise TransientError("x")
            return KnowledgeAnswer(abstained=True)

    world.supervisor.knowledge.knowledge = Flaky()
    _, case_id = world.submit()
    case = world.case(case_id)
    assert case["cost_usd"] == Decimal("0.021") and case["calls"] == 6
    text = render(world.supervisor)
    assert 'warrant_agent_retries_total{agent="politica"} 1.000000' in text
    assert "warrant_case_cost_usd_avg 0.021000" in text


def test_metrics_cover_the_spec(world):
    world.submit()
    world.submit("PED-001-02")
    world.submit("PED-001-03")
    text = render(world.supervisor)
    for expected in ('warrant_cases{state="escalado"} 1', 'warrant_decisions_total{outcome="automatico"} 1',
                     'warrant_agent_latency_seconds{agent="triage",quantile="0.95"}',
                     "warrant_pending_approvals 1", "warrant_audit_intact 1", "warrant_escalation_ratio 0.5"):
        assert expected in text
    assert "CLI-001" not in text and "CASE-" not in text


@pytest.mark.parametrize("values,q,expected", [([], 0.5, 0), ([1], 0.95, 1), ([1, 2, 3, 4], 0.5, 2),
                                               (list(range(1, 101)), 0.95, 95)])
def test_quantile(values, q, expected):
    assert quantile(values, q) == expected


def queue_for(world):
    def decide(approval_id, operator, verdict):
        world.gateway.decide(approval_id, verdict.approve, operator.name)

    return TestClient(create_app(world.supervisor, VERIFIER.verify, decide))


def revoke(client, case_id, roles=("approver", "operator")):
    return client.post(f"/queue/{case_id}/revoke", headers=kc(roles=roles), json={"reason": "fraude"})


def test_revoking_cancels_the_pending_approval(world):
    token, case_id = world.submit("PED-001-02")
    client = queue_for(world)
    assert revoke(client, case_id, roles=("approver",)).status_code == 403
    assert revoke(client, case_id).status_code == 200
    assert world.case(case_id)["state"] == "revocado"
    assert [a["status"] for a in world.gateway.approvals.values()] == ["rejected"]
    assert world.supervisor.process(token, case_id) == "revocado" and not world.gateway.executed
    assert revoke(client, case_id).status_code == 409
    assert "warrant_cases" in client.get("/metrics").text


def test_cannot_revoke_a_paid_case(world):
    _, case_id = world.submit()
    assert revoke(queue_for(world), case_id).status_code == 409


def test_cannot_revoke_when_approval_already_executed(world):
    _, case_id = world.submit("PED-001-02")
    world.gateway.decide(next(iter(world.gateway.approvals)), True, "otro")

    def reject(_):
        pass  # el Gateway responde 409: ya estaba resuelta

    with pytest.raises(Conflict):
        world.supervisor.revoke(case_id, "op", "tarde", reject)
    assert world.case(case_id)["state"] == "cerrado_reembolsado"


@pytest.mark.parametrize("step", ["triage", "orders", "knowledge", "risk"])
def test_revoke_while_processing_stops_before_paying(issuer, step):
    world = World(issuer=issuer)
    agent = getattr(world.supervisor, step)
    real = agent.run

    def run(*args):
        case_id = world.store.list_cases()[0]["id"]
        world.supervisor.revoke(case_id, "op", "detener")
        return real(*args)

    agent.run = run
    _, case_id = world.submit()
    assert world.case(case_id)["state"] == "revocado" and not world.gateway.executed


def test_revoke_during_payment_is_recorded_as_late(issuer):
    class RevokingGateway(SimulatedGateway):
        def refund(self, **call):
            world.supervisor.revoke(world.store.list_cases()[0]["id"], "op", "tarde")
            return super().refund(**call)

    world = World(issuer=issuer, gateway=RevokingGateway())
    _, case_id = world.submit()
    actions = {e["action"]: e["result"] for e in world.audit.events(case_id)}
    assert world.case(case_id)["state"] == "revocado"
    assert actions["caso.revocado"] == "pago_en_curso" and actions["revocacion.tardia"] == "ejecutado"
    assert world.store.get_operation("refund:PED-001-01")["status"] == "ejecutado"
