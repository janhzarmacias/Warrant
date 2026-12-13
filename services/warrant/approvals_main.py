"""`uvicorn --factory warrant.approvals_main:app` (puerto 9002)."""

import os

from .approvals import HttpDecider, create_app
from .config import build_supervisor, keycloak
from .telemetry import setup


def app():
    setup("warrant-approvals")
    verifier = keycloak()
    if verifier is None:
        raise RuntimeError("la cola de aprobación requiere KEYCLOAK_ISSUER")
    return create_app(build_supervisor(), verifier.verify, HttpDecider(os.environ["GATEWAY_URL"]))
