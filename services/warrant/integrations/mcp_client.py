"""Llamada síncrona a una herramienta MCP sobre HTTP con token de portador."""

from __future__ import annotations

import json

import anyio
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from ..errors import TransientError
from ..telemetry import current_headers


def call_tool(url: str, token: str, tool: str, arguments: dict, timeout: float = 10) -> dict:
    trace_headers = current_headers()  # fuera del bucle: conserva el contexto del caso

    async def run():
        headers = {"Authorization": f"Bearer {token}", **trace_headers}
        async with httpx2.AsyncClient(headers=headers, timeout=timeout) as http:
            async with Client(streamable_http_client(url, http_client=http)) as client:
                return await client.call_tool(tool, arguments)

    try:
        result = anyio.run(run)
    except Exception as exc:  # solo lecturas: reintentar no produce efectos
        raise TransientError(f"no se pudo llamar a {tool}") from exc
    if result.is_error:
        raise TransientError(f"la herramienta {tool} devolvió un error")
    return result.structured_content or json.loads(result.content[0].text)
