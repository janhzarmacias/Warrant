"""RF-01: API autenticada."""
import pytest
from fastapi.testclient import TestClient

from warrant.api.app import create_app

CLAIM = {"order_id": "PED-001-01", "text": "Llegó dañado"}


@pytest.fixture
def client(world):
    return TestClient(create_app(world.supervisor, demo_login=True))


def login(client, customer="CLI-001"):
    token = client.post("/demo/token", json={"customer_id": customer}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_create_and_read_case(client):
    headers = login(client)
    created = client.post("/cases", json=CLAIM, headers=headers)
    assert created.status_code == 201 and created.json()["state"] == "cerrado_reembolsado"
    case_id = created.json()["id"]
    assert client.get(f"/cases/{case_id}", headers=headers).json()["id"] == case_id
    assert client.post(f"/cases/{case_id}/resume", headers=headers).status_code == 200
    audit = client.get(f"/cases/{case_id}/audit", headers=headers).json()
    assert audit["intact"] and audit["events"]


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer x"}, {"Authorization": "Basic a"}])
def test_requires_valid_token(client, headers):
    assert client.post("/cases", json=CLAIM, headers=headers).status_code == 401


def test_other_customer_cannot_see_case(client):
    case_id = client.post("/cases", json=CLAIM, headers=login(client)).json()["id"]
    for path in ("", "/audit"):
        assert client.get(f"/cases/{case_id}{path}", headers=login(client, "CLI-002")).status_code == 404
    assert client.post(f"/cases/{case_id}/resume", headers=login(client, "CLI-002")).status_code == 404


@pytest.mark.parametrize("body", [
    {**CLAIM, "customer_id": "CLI-002"}, {**CLAIM, "amount": -1}, {**CLAIM, "text": ""},
    {**CLAIM, "order_id": "../x"}])
def test_invalid_claims_are_rejected(client, body):
    assert client.post("/cases", json=body, headers=login(client)).status_code == 422


def test_demo_login_is_off_by_default(world):
    client = TestClient(create_app(world.supervisor, demo_login=False))
    assert client.post("/demo/token", json={"customer_id": "CLI-001"}).status_code == 404
