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
from warrant.identity import ISSUER
from warrant.integrations.gateway import HttpGateway

PYTHON = os.environ.get("AGENT_GATEWAY_PYTHON")
pytestmark = pytest.mark.skipif(not PYTHON, reason="sin AGENT_GATEWAY_PYTHON")

AGENT_TOKEN, ADMIN_TOKEN = "demo-token-warrant", "admin-de-prueba"
ADMIN = {"Authorization": f"Bearer {ADMIN_TOKEN}"}


@pytest.fixture
def url(tmp_path, issuer):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = {**os.environ,
           "AGENT_GATEWAY_CONFIG": str(ROOT / "policies" / "gateway.yaml"),
           "AGENT_GATEWAY_AUDIT": str(tmp_path / "audit.jsonl"),
           "AGENT_GATEWAY_DB": str(tmp_path / "gateway.db"),
           "AGENT_GATEWAY_ADMIN_TOKEN": ADMIN_TOKEN,
           "AGENT_GATEWAY_DELEGATION_ISSUER": ISSUER,
           "AGENT_GATEWAY_DELEGATION_PUBLIC_KEY_FILE": str(tmp_path / "public.pem")}
    (tmp_path / "public.pem").write_bytes(issuer.public_pem())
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


def delegated(issuer, amount, order, subject="CLI-001", cap=None):
    """La misma cadena que construye el supervisor: cliente -> supervisor -> reembolso."""
    root = issuer.verifier.verify(issuer.issue(subject, "warrant-api", {"reembolso:emitir"}), "warrant-api")
    mine = issuer.verifier.verify(issuer.delegate(root, "supervisor", "warrant-api", {"reembolso:emitir"}),
                                  "warrant-api")
    return issuer.delegate(mine, "reembolso", "agent-gateway", {"reembolso:emitir"}, order_id=order,
                           max_amount=cap or Decimal(amount))


def refund(url, issuer, amount, risk="bajo", order="PED-001-01", token=None, key=None):
    return HttpGateway(url, AGENT_TOKEN).refund(
        order_id=order, amount=Decimal(amount), risk=risk, operation_key=key or f"refund:{order}",
        on_behalf_of="CLI-001", delegated_token=token or delegated(issuer, amount, order))


@pytest.mark.parametrize("amount,risk,status", [
    ("0.01", "bajo", GatewayStatus.EXECUTED), ("25.00", "bajo", GatewayStatus.EXECUTED),
    ("25.01", "bajo", GatewayStatus.APPROVAL_REQUIRED), ("100.00", "bajo", GatewayStatus.APPROVAL_REQUIRED),
    ("100.01", "bajo", GatewayStatus.DENIED), ("10", "medio", GatewayStatus.APPROVAL_REQUIRED),
    ("10", "alto", GatewayStatus.DENIED),
])
def test_thresholds_match_warrant(url, issuer, amount, risk, status):
    assert refund(url, issuer, amount, risk).status is status


@pytest.mark.parametrize("bad", ["otro", AGENT_TOKEN])
def test_static_or_unknown_token_cannot_move_money(url, issuer, bad):
    assert refund(url, issuer, "10", token=bad).status is GatewayStatus.DENIED


def test_gateway_enforces_the_delegated_cap(url, issuer):
    result = refund(url, issuer, "20", token=delegated(issuer, "10", "PED-001-01"))
    assert result.status is GatewayStatus.DENIED and result.reason == "delegation_amount_cap"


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


def test_same_operation_key_is_not_repeated(url, issuer):
    first, second = refund(url, issuer, "50"), refund(url, issuer, "50")
    assert first.approval_id == second.approval_id
