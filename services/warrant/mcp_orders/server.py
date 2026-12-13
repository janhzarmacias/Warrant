"""Servidor MCP de pedidos (solo lectura). La identidad sale del token, nunca de un argumento."""

from __future__ import annotations

import os
from typing import Any

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.applications import Starlette

from ..errors import AuthError, NotFound
from .service import AUDIENCE, OrderService

_READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)


class _Verifier:
    def __init__(self, service: OrderService) -> None:
        self.service = service

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            grant = self.service.verifier.verify(token, AUDIENCE)
        except AuthError:
            return None
        return AccessToken(token=token, client_id=grant.actors[-1] if grant.actors else grant.subject,
                           scopes=sorted(grant.scopes), subject=grant.subject)


def _token() -> str:
    access = get_access_token()
    if not access:
        raise PermissionError("petición sin identidad")
    return access.token


def _guarded(call) -> dict[str, Any]:
    try:
        return {"ok": True, "data": call()}
    except NotFound:
        return {"ok": False, "error": "no_encontrado"}
    except AuthError:
        return {"ok": False, "error": "no_autorizado"}


def create_app(service: OrderService, public_url: str = "http://localhost:9001/mcp") -> Starlette:
    server = MCPServer(
        "warrant-pedidos",
        token_verifier=_Verifier(service),
        auth=AuthSettings(issuer_url="http://localhost:9000", resource_server_url=public_url,
                          validate_token_resource=False),  # el `aud` lo comprueba nuestro verificador
    )

    @server.tool(annotations=_READ_ONLY)
    def obtener_pedido(pedido: str) -> dict[str, Any]:
        """Devuelve un pedido del cliente del token."""
        return _guarded(lambda: service.get_order(_token(), pedido))

    @server.tool(annotations=_READ_ONLY)
    def listar_pedidos() -> dict[str, Any]:
        """Lista los pedidos recientes del cliente del token."""
        return _guarded(lambda: service.list_orders(_token()))

    @server.tool(annotations=_READ_ONLY)
    def listar_reclamos_previos(excluir_caso: str = "") -> dict[str, Any]:
        """Reclamos anteriores del cliente del token."""
        return _guarded(lambda: service.list_prior_claims(_token(), excluir_caso))

    hosts = ["localhost:*", "127.0.0.1:*", "mcp-orders:*"]
    # Nombre con el que se le llama en otros despliegues (con y sin puerto).
    for name in filter(None, os.environ.get("ORDERS_ALLOWED_HOSTS", "").split(",")):
        hosts += [name.strip(), f"{name.strip()}:*"]
    return server.streamable_http_app(
        streamable_http_path="/mcp", stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=hosts,
            allowed_origins=[f"http://{h}" for h in hosts]),
    )
