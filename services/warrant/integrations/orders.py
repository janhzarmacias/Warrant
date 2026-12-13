"""Acceso a pedidos del agente de Pedidos: en el mismo proceso o por MCP."""

from __future__ import annotations

from typing import Protocol

from ..errors import NotFound
from ..mcp_orders.service import OrderService
from .mcp_client import call_tool


class OrdersGateway(Protocol):
    def get_order(self, token: str, order_id: str) -> dict: ...
    def list_prior_claims(self, token: str, exclude_case: str = "") -> list[dict]: ...


class InProcessOrders:
    def __init__(self, service: OrderService) -> None:
        self.get_order = service.get_order
        self.list_prior_claims = service.list_prior_claims


class McpOrders:
    def __init__(self, url: str) -> None:
        self.url = url

    def _call(self, token: str, tool: str, arguments: dict):
        reply = call_tool(self.url, token, tool, arguments)
        if not reply["ok"]:
            raise NotFound(reply["error"])
        return reply["data"]

    def get_order(self, token: str, order_id: str) -> dict:
        return self._call(token, "obtener_pedido", {"pedido": order_id})

    def list_prior_claims(self, token: str, exclude_case: str = "") -> list[dict]:
        return self._call(token, "listar_reclamos_previos", {"excluir_caso": exclude_case})
