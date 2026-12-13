"""Contrato común: cada agente declara su alcance máximo y recibe solo un token acotado."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AgentSpec:
    name: str
    audience: str
    max_scopes: frozenset[str]


TRIAGE = AgentSpec("triage", "agent-triage", frozenset({"reclamo:leer"}))
ORDERS = AgentSpec("pedidos", "mcp-orders", frozenset({"pedidos:leer", "reclamos:leer"}))
POLICY = AgentSpec("politica", "clearance", frozenset({"politicas:leer"}))
REFUND = AgentSpec("reembolso", "agent-gateway", frozenset({"reembolso:emitir"}))
