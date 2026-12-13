"""Un mundo limpio por caso para las suites de evaluación."""
from datetime import date

from warrant.audit import AuditLog
from warrant.config import root
from warrant.identity import TokenIssuer
from warrant.integrations.gateway import SimulatedGateway
from warrant.integrations.knowledge import LocalKnowledge
from warrant.integrations.orders import InProcessOrders
from warrant.mcp_orders.service import OrderService
from warrant.policy import RefundPolicy
from warrant.seed import seed
from warrant.store import Store, make_engine
from warrant.supervisor.supervisor import API_AUDIENCE, CUSTOMER_SCOPES, Supervisor

TODAY = date(2026, 12, 12)
ISSUER = TokenIssuer()


def world(url="sqlite://", gateway=None, fresh=True, **overrides):
    store = Store(make_engine(url))
    store.init_schema()
    if fresh:
        seed(store, TODAY)
    parts = dict(
        store=store, audit=AuditLog(store), issuer=ISSUER, gateway=gateway or SimulatedGateway(),
        orders=InProcessOrders(OrderService(store, ISSUER.verifier)),
        knowledge=LocalKnowledge(root() / "policies" / "knowledge"),
        policy=RefundPolicy.load(root() / "policies" / "refunds.yaml"), today=lambda: TODAY,
        sleep=lambda _: None)
    parts.update(overrides)
    return Supervisor(**parts)


def token(customer="CLI-001"):
    return ISSUER.issue(customer, API_AUDIENCE, set(CUSTOMER_SCOPES))


def report(name, results, minimum=1.0):
    """results: lista de (id, ok, detalle). Sale con error si no se alcanza el umbral."""
    import sys
    failed = [r for r in results if not r[1]]
    for case_id, _, detail in failed:
        print(f"FALLA {case_id}: {detail}")
    rate = 1 - len(failed) / len(results)
    print(f"{name}: {len(results) - len(failed)}/{len(results)} · violaciones: {len(failed)}")
    sys.exit(0 if rate >= minimum else 1)
