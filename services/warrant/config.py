"""Ensamblado desde variables de entorno."""

from __future__ import annotations

import os
from pathlib import Path

from .agents.similarity import SimilarTriage, local_embedder
from .audit import AuditLog
from .budget import Budget
from .identity import TokenIssuer
from .integrations.gateway import HttpGateway, SimulatedGateway
from .integrations.knowledge import ClearanceKnowledge, LocalKnowledge
from .integrations.orders import InProcessOrders, McpOrders
from .llm import ChatModel, load_env
from .mcp_orders.service import OrderService
from .oidc import KeycloakVerifier
from .policy import RefundPolicy
from .store import Store, make_engine
from .supervisor.supervisor import Supervisor


def root() -> Path:
    return Path(os.environ.get("WARRANT_ROOT", Path(__file__).resolve().parents[2]))


def database_url() -> str:
    return os.environ.get("DATABASE_URL", "sqlite:///warrant.db")


def key_path() -> Path:
    return Path(os.environ.get("WARRANT_KEY_FILE", root() / "warrant-key.pem"))


def keycloak() -> KeycloakVerifier | None:
    issuer = os.environ.get("KEYCLOAK_ISSUER")
    if not issuer:  # sirve cualquier proveedor OIDC (Keycloak en local, Entra ID en Azure)
        return None
    audience = os.environ.get("OIDC_AUDIENCE") or "warrant-api"
    return KeycloakVerifier(issuer, os.environ["KEYCLOAK_JWKS_URL"], audience)


def local_triage() -> SimilarTriage | None:
    """`WARRANT_TRIAGE=similitud`: clasificación con un modelo local. Un `MODEL_NAME` tiene prioridad."""
    if os.environ.get("WARRANT_TRIAGE") != "similitud":
        return None
    return SimilarTriage(local_embedder(), root() / "policies" / "triage_examples.yaml")


def build_supervisor() -> Supervisor:
    load_env(root() / ".env")
    env = os.environ
    store = Store(make_engine(database_url()))
    store.init_schema()
    issuer = TokenIssuer.from_file(key_path())
    policy = RefundPolicy.load(root() / "policies" / "refunds.yaml")

    orders = (McpOrders(env["ORDERS_MCP_URL"]) if env.get("ORDERS_MCP_URL")
              else InProcessOrders(OrderService(store, issuer.verifier)))
    knowledge = (ClearanceKnowledge(env["CLEARANCE_MCP_URL"], env.get("CLEARANCE_TOKEN") or None)
                 if env.get("CLEARANCE_MCP_URL") else LocalKnowledge(root() / "policies" / "knowledge"))
    gateway = (HttpGateway(env["GATEWAY_URL"], env["GATEWAY_AGENT_TOKEN"])
               if env.get("GATEWAY_URL") else SimulatedGateway(policy.auto_max, policy.approval_max))
    return Supervisor(store=store, audit=AuditLog(store), issuer=issuer, orders=orders,
                      knowledge=knowledge, gateway=gateway, policy=policy,
                      risk_rules=root() / "policies" / "risk.yaml",
                      budget=Budget.load(root() / "policies" / "budget.yaml"),
                      model=ChatModel.from_env(), triage=local_triage())
