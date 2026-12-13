"""API de casos."""

from __future__ import annotations

import os
import time

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from ..config import build_supervisor, keycloak
from ..domain import ClaimRequest
from ..errors import AuthError, NotFound
from ..oidc import KeycloakVerifier
from ..supervisor.supervisor import API_AUDIENCE, CUSTOMER_SCOPES, Supervisor
from ..telemetry import setup


class DemoLogin(BaseModel):
    customer_id: str


def create_app(supervisor: Supervisor | None = None, demo_login: bool | None = None,
               oidc: KeycloakVerifier | None = None) -> FastAPI:
    if supervisor is None:
        setup("warrant-api")
        supervisor, oidc = build_supervisor(), oidc or keycloak()
    if demo_login is None:
        demo_login = os.environ.get("WARRANT_DEMO_LOGIN") == "1"
    app = FastAPI(title="Warrant", version="0.2.0")

    def exchange(token: str) -> str:
        """Token de Keycloak -> token de Warrant del mismo cliente, que no vive más que el original."""
        person = oidc.verify(token)
        if "customer" not in person.roles or not person.customer_id:
            raise AuthError("no es un cliente")
        ttl = max(1, min(900, person.expires_at - int(time.time())))
        return supervisor.issuer.issue(person.customer_id, API_AUDIENCE, set(CUSTOMER_SCOPES), ttl=ttl)

    def bearer(authorization: str = Header(default="")) -> str:
        scheme, _, token = authorization.partition(" ")
        try:
            if scheme.lower() != "bearer":
                raise AuthError("falta el token")
            try:
                supervisor.issuer.verifier.verify(token, API_AUDIENCE)
            except AuthError:
                if oidc is None:
                    raise
                token = exchange(token)
        except AuthError as exc:
            raise HTTPException(401, "no autorizado", {"WWW-Authenticate": "Bearer"}) from exc
        return token

    def view(token: str, case_id: str) -> dict:
        try:
            case = supervisor.owned_case(token, case_id)
        except NotFound as exc:
            raise HTTPException(404, "caso no encontrado") from exc
        except AuthError as exc:
            raise HTTPException(403, "alcance insuficiente") from exc
        shown = {k: case[k] for k in ("id", "order_id", "state", "category", "message", "created_at", "closed_at")}
        if case["message_status"] == "borrador":  # pendiente de que una persona lo apruebe
            shown["message"] = "Su caso está en revisión."
        return shown

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    if demo_login:  # emite tokens sin contraseña: solo para la demo local
        @app.post("/demo/token")
        def demo_token(login: DemoLogin) -> dict:
            return {"access_token": supervisor.issuer.issue(login.customer_id, API_AUDIENCE, set(CUSTOMER_SCOPES))}

    @app.post("/cases", status_code=201)
    def create_case(claim: ClaimRequest, token: str = Depends(bearer)) -> dict:
        try:
            case_id = supervisor.submit(token, claim)
        except AuthError as exc:
            raise HTTPException(403, "alcance insuficiente") from exc
        return view(token, case_id)

    @app.get("/cases/{case_id}")
    def get_case(case_id: str, token: str = Depends(bearer)) -> dict:
        return view(token, case_id)

    @app.post("/cases/{case_id}/resume")
    def resume(case_id: str, token: str = Depends(bearer)) -> dict:
        view(token, case_id)
        supervisor.process(token, case_id)
        return view(token, case_id)

    @app.get("/cases/{case_id}/audit")
    def case_audit(case_id: str, token: str = Depends(bearer)) -> dict:
        view(token, case_id)
        ok, bad = supervisor.audit.verify()
        return {"intact": ok, "first_bad_seq": bad, "events": supervisor.audit.events(case_id)}

    return app
