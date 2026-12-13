from datetime import date
from pathlib import Path

import pytest

from warrant.audit import AuditLog
from warrant.domain import ClaimRequest
from warrant.identity import TokenIssuer
from warrant.integrations.gateway import SimulatedGateway
from warrant.integrations.knowledge import LocalKnowledge
from warrant.integrations.orders import InProcessOrders
from warrant.mcp_orders.service import OrderService
from warrant.policy import RefundPolicy
from warrant.seed import seed
from warrant.store import Store, make_engine
from warrant.supervisor.supervisor import API_AUDIENCE, CUSTOMER_SCOPES, Supervisor

ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 12)


class World:
    def __init__(self, url="sqlite://", issuer=None, gateway=None, seed_data=True, **overrides):
        self.store = Store(make_engine(url))
        self.store.init_schema()
        if seed_data:
            seed(self.store, TODAY)
        self.issuer = issuer or TokenIssuer()
        self.gateway = gateway or SimulatedGateway()
        self.policy = RefundPolicy.load(ROOT / "policies" / "refunds.yaml")
        self.sleeps: list[float] = []
        parts = dict(
            store=self.store, audit=AuditLog(self.store), issuer=self.issuer, gateway=self.gateway,
            orders=InProcessOrders(OrderService(self.store, self.issuer.verifier)),
            knowledge=LocalKnowledge(ROOT / "policies" / "knowledge"), policy=self.policy,
            today=lambda: TODAY, sleep=self.sleeps.append)
        parts.update(overrides)
        self.supervisor = Supervisor(**parts)
        self.audit = self.supervisor.audit

    def token(self, customer="CLI-001", scopes=CUSTOMER_SCOPES):
        return self.issuer.issue(customer, API_AUDIENCE, set(scopes))

    def submit(self, order_id="PED-001-01", text="Llegó dañado.", amount=None, customer=None):
        token = self.token(customer or f"CLI-{order_id.split('-')[1]}")
        case_id = self.supervisor.submit(token, ClaimRequest(order_id=order_id, text=text, amount=amount))
        return token, case_id

    def case(self, case_id):
        return self.store.get_case(case_id)


@pytest.fixture(scope="session")
def issuer():
    return TokenIssuer()


@pytest.fixture
def world(issuer):
    return World(issuer=issuer)
