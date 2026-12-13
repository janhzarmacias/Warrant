"""Acciones con efectos: Agent Gateway por HTTP, o un sustituto con las mismas reglas."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Protocol

import httpx

from ..domain import GatewayResult, GatewayStatus
from ..errors import TransientError, UnknownOutcome
from ..telemetry import current_headers

# Agent Gateway v0.2 no registra `emitir_reembolso`: su herramienta de reembolso se llama así.
TOOL = "payments.refund"


class ActionGateway(Protocol):
    def refund(self, *, order_id: str, amount: Decimal, risk: str, operation_key: str,
               on_behalf_of: str, delegated_token: str | None = None) -> GatewayResult: ...

    def approval(self, approval_id: str) -> GatewayResult: ...


class SimulatedGateway:
    """Mismas reglas que policies/gateway.yaml, en memoria. Para pruebas y demo sin Docker."""

    def __init__(self, auto_max: Decimal = Decimal(25), approval_max: Decimal = Decimal(100)) -> None:
        self.auto_max, self.approval_max = auto_max, approval_max
        self.executed: list[dict] = []
        self.approvals: dict[str, dict] = {}

    def refund(self, *, order_id, amount, risk, operation_key, on_behalf_of, delegated_token=None) -> GatewayResult:
        call = {"order_id": order_id, "amount": amount, "operation_key": operation_key,
                "on_behalf_of": on_behalf_of}
        if amount <= 0 or amount > self.approval_max or risk not in ("bajo", "medio"):
            return GatewayResult(status=GatewayStatus.DENIED, reason="argument_rule")
        if amount > self.auto_max or risk == "medio":
            approval_id = uuid.uuid4().hex
            self.approvals[approval_id] = {**call, "status": "pending"}
            return GatewayResult(status=GatewayStatus.APPROVAL_REQUIRED, approval_id=approval_id,
                                 reason="argument_rule_approval")
        self.executed.append(call)
        return GatewayResult(status=GatewayStatus.EXECUTED, reason="policy_allows")

    def decide(self, approval_id: str, approve: bool, approver: str) -> None:
        item = self.approvals[approval_id]
        if item["status"] != "pending":
            raise ValueError("la aprobación ya se resolvió")
        if approver in (item["on_behalf_of"], "warrant-refund"):
            raise PermissionError("segregation_of_duties")
        item["status"] = "approved" if approve else "rejected"
        if approve:
            self.executed.append({k: v for k, v in item.items() if k != "status"})

    def approval(self, approval_id: str) -> GatewayResult:
        status = self.approvals[approval_id]["status"]
        mapped = {"pending": GatewayStatus.PENDING, "approved": GatewayStatus.EXECUTED,
                  "rejected": GatewayStatus.DENIED}[status]
        return GatewayResult(status=mapped, reason=status, approval_id=approval_id)


class HttpGateway:
    def __init__(self, base_url: str, agent_token: str, agent_id: str = "warrant-refund",
                 client: httpx.Client | None = None) -> None:
        self.client = client or httpx.Client(base_url=base_url, timeout=10)
        self.headers = {"Authorization": f"Bearer {agent_token}", "X-Agent-Id": agent_id}

    def refund(self, *, order_id, amount, risk, operation_key, on_behalf_of, delegated_token=None) -> GatewayResult:
        """Con token delegado, el Gateway toma de él la persona, el tope y el pedido."""
        headers = {**self.headers, **current_headers()}
        if delegated_token:
            headers["Authorization"] = f"Bearer {delegated_token}"
        body = {
            "tool": TOOL,
            "arguments": {"order_id": order_id, "amount": float(amount), "risk_score": risk,
                          "operation_key": operation_key},
            "on_behalf_of": on_behalf_of,
        }
        try:
            response = self.client.post("/v1/tool-calls", json=body, headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise TransientError("gateway inaccesible") from exc
        except httpx.HTTPError as exc:
            raise UnknownOutcome("sin respuesta del gateway") from exc

        if response.status_code == 429:
            return GatewayResult(status=GatewayStatus.RATE_LIMITED, reason="rate_limited",
                                 retry_after=float(response.headers.get("Retry-After", 1)))
        if response.status_code >= 500:
            raise UnknownOutcome(f"gateway respondió {response.status_code}")
        data = _json(response)
        if response.status_code == 200 and data.get("decision") == "allowed":
            return GatewayResult(status=GatewayStatus.EXECUTED, reason=str(data.get("reason", "")))
        if response.status_code == 202 and data.get("approval_id"):
            return GatewayResult(status=GatewayStatus.APPROVAL_REQUIRED, approval_id=data["approval_id"],
                                 reason=str(data.get("reason", "")))
        if response.status_code in (401, 403, 422):
            return GatewayResult(status=GatewayStatus.DENIED,
                                 reason=str(data.get("reason") or data.get("detail") or response.status_code))
        raise UnknownOutcome(f"respuesta inesperada: {response.status_code}")

    def approval(self, approval_id: str) -> GatewayResult:
        try:
            response = self.client.get(f"/v1/approvals/{approval_id}", headers=self.headers)
        except httpx.HTTPError as exc:
            raise TransientError("gateway inaccesible") from exc
        if response.status_code != 200:
            raise TransientError(f"no se pudo consultar la aprobación: {response.status_code}")
        data = _json(response)
        status = data.get("status")
        mapped = {"pending": GatewayStatus.PENDING, "approved": GatewayStatus.EXECUTED,
                  "rejected": GatewayStatus.DENIED, "expired": GatewayStatus.DENIED}.get(status)
        if mapped is None:
            raise TransientError(f"estado de aprobación desconocido: {status}")
        revoked = str(data.get("decision_note") or "").startswith("revoked_before_execution")
        return GatewayResult(status=mapped, reason="revoked" if revoked else status, approval_id=approval_id)


def _json(response: httpx.Response) -> dict:
    try:
        data = response.json()
    except ValueError as exc:
        raise UnknownOutcome("respuesta ilegible del gateway") from exc
    return data if isinstance(data, dict) else {}
