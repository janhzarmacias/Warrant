"""RF-05 y RF-07: adaptadores de Clearance y Agent Gateway contra respuestas con su forma real."""
import json
from decimal import Decimal

import httpx
import pytest

from warrant.domain import Category, GatewayStatus
from warrant.errors import TransientError, UnknownOutcome
from warrant.integrations.gateway import HttpGateway
from warrant.integrations.knowledge import ClearanceKnowledge, LocalKnowledge


def gateway(handler):
    client = httpx.Client(base_url="http://gw", transport=httpx.MockTransport(handler))
    return HttpGateway("http://gw", "tok", client=client)


def call(gw):
    return gw.refund(order_id="P1", amount=Decimal("10.50"), risk="bajo", operation_key="refund:P1",
                     on_behalf_of="CLI-001")


def test_request_shape():
    seen = {}

    def handler(request):
        seen.update(headers=request.headers, body=json.loads(request.content))
        return httpx.Response(200, json={"decision": "allowed", "reason": "policy_allows", "result": {}})

    assert call(gateway(handler)).status is GatewayStatus.EXECUTED
    assert seen["headers"]["x-agent-id"] == "warrant-refund"
    assert seen["headers"]["authorization"] == "Bearer tok"
    assert seen["body"] == {"tool": "payments.refund", "on_behalf_of": "CLI-001", "arguments": {
        "order_id": "P1", "amount": 10.5, "risk_score": "bajo", "operation_key": "refund:P1"}}


@pytest.mark.parametrize("response,status", [
    (httpx.Response(202, json={"decision": "approval_required", "approval_id": "a1"}),
     GatewayStatus.APPROVAL_REQUIRED),
    (httpx.Response(403, json={"decision": "denied", "reason": "argument_rule:x"}), GatewayStatus.DENIED),
    (httpx.Response(401, json={"detail": "invalid_credentials"}), GatewayStatus.DENIED),
    (httpx.Response(422, json={"decision": "invalid"}), GatewayStatus.DENIED),
    (httpx.Response(429, json={"decision": "denied"}, headers={"Retry-After": "3"}), GatewayStatus.RATE_LIMITED),
])
def test_responses(response, status):
    assert call(gateway(lambda _: response)).status is status


@pytest.mark.parametrize("response", [httpx.Response(500), httpx.Response(200, text="?"),
                                      httpx.Response(200, json={"decision": "otra"})])
def test_ambiguous_responses_are_never_retried(response):
    with pytest.raises(UnknownOutcome):
        call(gateway(lambda _: response))


@pytest.mark.parametrize("error,expected", [(httpx.ConnectError, TransientError),
                                            (httpx.ReadTimeout, UnknownOutcome)])
def test_network_errors(error, expected):
    def handler(request):
        raise error("x", request=request)

    with pytest.raises(expected):
        call(gateway(handler))


@pytest.mark.parametrize("status,expected", [("pending", GatewayStatus.PENDING),
                                             ("approved", GatewayStatus.EXECUTED),
                                             ("rejected", GatewayStatus.DENIED),
                                             ("expired", GatewayStatus.DENIED)])
def test_approval_status(status, expected):
    assert gateway(lambda _: httpx.Response(200, json={"status": status})).approval("a").status is expected


def test_approval_query_failure_is_transient():
    with pytest.raises(TransientError):
        gateway(lambda _: httpx.Response(404)).approval("a")


def clearance(reply):
    return ClearanceKnowledge("http://c/mcp", "ct", caller=lambda url, token, tool, args: reply)


def test_clearance_citations_are_kept():
    reply = {"answer": "r [1]", "abstained": False, "citations": [
        {"doc_id": "SOP-003", "title": "Reembolsos", "section": "Plazo", "classification": "interno"}]}
    answer = clearance(reply).ask("t", Category.DAMAGED)
    assert not answer.abstained and answer.citations[0].doc_id == "SOP-003"


@pytest.mark.parametrize("reply", [{"abstained": True, "citations": []},
                                   {"abstained": False, "citations": []}, {}])
def test_clearance_without_support_means_no_rule(reply):
    assert clearance(reply).ask("t", Category.LATE).abstained


def test_local_knowledge_filters_by_role(tmp_path):
    from conftest import ROOT
    directory = ROOT / "policies" / "knowledge"
    assert LocalKnowledge(directory, "empleado").ask("t", Category.DAMAGED).abstained
    assert not LocalKnowledge(directory, "soporte").ask("t", Category.DAMAGED).abstained
