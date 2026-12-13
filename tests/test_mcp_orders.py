"""RF-06: servidor MCP real sobre HTTP, limitado al cliente del token."""
import socket
import threading
import time

import pytest
import uvicorn
from conftest import World

from warrant.errors import NotFound, TransientError
from warrant.integrations.orders import McpOrders
from warrant.mcp_orders.server import create_app
from warrant.mcp_orders.service import AUDIENCE, OrderService


@pytest.fixture(scope="module")
def served(issuer, tmp_path_factory):
    world = World(f"sqlite:///{tmp_path_factory.mktemp('mcp') / 'w.db'}", issuer)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    app = create_app(OrderService(world.store, issuer.verifier))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield McpOrders(f"http://127.0.0.1:{port}/mcp"), issuer
    server.should_exit = True
    thread.join(5)


def token(issuer, customer="CLI-001", audience=AUDIENCE, scopes=("pedidos:leer", "reclamos:leer")):
    return issuer.issue(customer, audience, set(scopes))


def test_reads_own_order(served):
    orders, issuer = served
    assert orders.get_order(token(issuer), "PED-001-01")["customer_id"] == "CLI-001"
    assert orders.list_prior_claims(token(issuer)) == []


def test_cannot_read_another_customers_order(served):
    orders, issuer = served
    with pytest.raises(NotFound):
        orders.get_order(token(issuer), "PED-002-01")


def test_missing_scope_is_refused(served):
    orders, issuer = served
    with pytest.raises(NotFound):
        orders.get_order(token(issuer, scopes=("reclamos:leer",)), "PED-001-01")


def test_token_for_another_audience_is_refused(served):
    orders, issuer = served
    with pytest.raises(TransientError):
        orders.get_order(token(issuer, audience="agent-gateway"), "PED-001-01")


def test_list_is_filtered_by_subject(world):
    service = OrderService(world.store, world.issuer.verifier)
    found = service.list_orders(token(world.issuer))
    assert len(found) == 6 and {o["customer_id"] for o in found} == {"CLI-001"}


@pytest.mark.parametrize("allowed,host,accepted", [
    ("", "warrant-orders", False), ("warrant-orders", "warrant-orders", True),
    ("warrant-orders", "warrant-orders:80", True), ("warrant-orders", "otro", False)])
def test_host_names_are_checked(world, monkeypatch, allowed, host, accepted):
    """Con un token válido, un nombre de host no permitido se rechaza con 421."""
    from starlette.testclient import TestClient

    monkeypatch.setenv("ORDERS_ALLOWED_HOSTS", allowed)
    app = create_app(OrderService(world.store, world.issuer.verifier))
    headers = {"Authorization": f"Bearer {token(world.issuer)}"}
    with TestClient(app, base_url=f"http://{host}") as client:
        assert (client.post("/mcp", json={}, headers=headers).status_code != 421) is accepted
