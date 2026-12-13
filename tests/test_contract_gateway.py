"""Contrato contra un Agent Gateway REAL (RF-07). Se omite si no se indica cuál.

`AGENT_GATEWAY_PYTHON` = intérprete de un entorno con Agent Gateway instalado. Se levanta como
proceso aparte con `policies/gateway.yaml` y bases temporales.
"""
import os
import socket
import subprocess
import time
from decimal import Decimal

import httpx
import pytest
from conftest import ROOT, World

from warrant.domain import GatewayStatus
from warrant.integrations.gateway import HttpGateway

PYTHON = os.environ.get("AGENT_GATEWAY_PYTHON")
pytestmark = pytest.mark.skipif(not PYTHON, reason="sin AGENT_GATEWAY_PYTHON")

AGENT_TOKEN, ADMIN_TOKEN = "demo-token-warrant", "admin-de-prueba"
ADMIN = {"Authorization": f"Bearer {ADMIN_TOKEN}"}


@pytest.fixture
def url(tmp_path):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = {**os.environ,
           "AGENT_GATEWAY_CONFIG": str(ROOT / "policies" / "gateway.yaml"),
           "AGENT_GATEWAY_AUDIT": str(tmp_path / "audit.jsonl"),
           "AGENT_GATEWAY_DB": str(tmp_path / "gateway.db"),
           "AGENT_GATEWAY_ADMIN_TOKEN": ADMIN_TOKEN}
    process = subprocess.Popen(
        [PYTHON, "-m", "uvicorn", "--factory", "agent_gateway.app:app_from_env", "--port", str(port),
         "--log-level", "error"], env=env)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(150):
            try:
                httpx.get(f"{base}/healthz", timeout=1).raise_for_status()
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        else:
            pytest.fail("el Gateway no arrancó")
        yield base
    finally:
        if os.name == "nt":  # el python de un venv es un lanzador: cerrar también a su hijo
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)
        else:
            process.terminate()
        process.wait(10)


def refund(url, amount, risk="bajo", order="PED-001-01", token=AGENT_TOKEN):
    return HttpGateway(url, token).refund(order_id=order, amount=Decimal(amount), risk=risk,
                                          operation_key=f"refund:{order}", on_behalf_of="CLI-001")


@pytest.mark.parametrize("amount,risk,status", [
    ("0.01", "bajo", GatewayStatus.EXECUTED), ("25.00", "bajo", GatewayStatus.EXECUTED),
    ("25.01", "bajo", GatewayStatus.APPROVAL_REQUIRED), ("100.00", "bajo", GatewayStatus.APPROVAL_REQUIRED),
    ("100.01", "bajo", GatewayStatus.DENIED), ("10", "medio", GatewayStatus.APPROVAL_REQUIRED),
    ("10", "alto", GatewayStatus.DENIED),
])
def test_thresholds_match_warrant(url, amount, risk, status):
    assert refund(url, amount, risk).status is status


def test_bad_token_is_denied(url):
    assert refund(url, "10", token="otro").status is GatewayStatus.DENIED


@pytest.mark.parametrize("approve,state", [(True, "cerrado_reembolsado"), (False, "cerrado_denegado")])
def test_case_with_human_approval(url, issuer, approve, state):
    world = World(issuer=issuer, gateway=HttpGateway(url, AGENT_TOKEN))
    token, case_id = world.submit("PED-001-02")
    assert world.case(case_id)["state"] == "esperando_aprobacion"
    assert world.supervisor.process(token, case_id) == "esperando_aprobacion"

    approval = world.store.get_operation("refund:PED-001-02")["approval_id"]
    shown = httpx.get(f"{url}/v1/approvals/{approval}", headers=ADMIN).json()
    assert shown["on_behalf_of"] == "CLI-001" and shown["arguments"]["order_id"] == "PED-001-02"
    httpx.post(f"{url}/v1/approvals/{approval}/decision", headers=ADMIN,
               json={"approve": approve, "approver": "operador"}).raise_for_status()
    assert world.supervisor.process(token, case_id) == state


def test_automatic_case_and_gateway_audit(url, issuer):
    world = World(issuer=issuer, gateway=HttpGateway(url, AGENT_TOKEN))
    _, case_id = world.submit()
    assert world.case(case_id)["state"] == "cerrado_reembolsado"
    assert httpx.get(f"{url}/v1/audit/verify", headers=ADMIN).json()["ok"]


def test_suspended_agent_cannot_move_money(url, issuer):
    httpx.post(f"{url}/v1/agents/warrant-refund/suspend", headers=ADMIN, json={}).raise_for_status()
    world = World(issuer=issuer, gateway=HttpGateway(url, AGENT_TOKEN))
    _, case_id = world.submit()
    assert world.case(case_id)["state"] == "escalado"


def test_revoked_approval_goes_to_a_person(url, issuer):
    world = World(issuer=issuer, gateway=HttpGateway(url, AGENT_TOKEN))
    token, case_id = world.submit("PED-001-02")
    approval = world.store.get_operation("refund:PED-001-02")["approval_id"]
    httpx.post(f"{url}/v1/agents/warrant-refund/suspend", headers=ADMIN, json={}).raise_for_status()
    refused = httpx.post(f"{url}/v1/approvals/{approval}/decision", headers=ADMIN, json={"approve": True})
    assert refused.status_code == 409
    assert world.supervisor.process(token, case_id) == "escalado"


def test_gateway_has_no_idempotency(url):
    """Documenta el hueco que cubre Warrant (ADR 008). Si empieza a fallar, el Gateway ya lo resuelve."""
    first, second = refund(url, "50"), refund(url, "50")
    assert first.approval_id != second.approval_id
