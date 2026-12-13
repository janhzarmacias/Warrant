"""Cola de aprobación (RF-12): API y vista mínima para operadores.

La identidad del operador llega hasta el Gateway: Warrant reenvía su token y no decide por él.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field

from .domain import CaseState
from .errors import AuthError, Conflict, NotFound, TransientError
from .identity import Grant
from .metrics import render
from .oidc import Person
from .supervisor.supervisor import Supervisor


@dataclass(frozen=True)
class Operator:
    name: str
    token: str
    customer_id: str | None = None
    roles: frozenset[str] = frozenset()


class Revocation(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class Verdict(BaseModel):
    approve: bool
    comment: str = Field(min_length=3, max_length=500)


class HttpDecider:
    def __init__(self, base_url: str, client: httpx.Client | None = None) -> None:
        self.client = client or httpx.Client(base_url=base_url, timeout=15)

    def __call__(self, approval_id: str, operator: Operator, verdict: Verdict) -> None:
        try:
            response = self.client.post(
                f"/v1/approvals/{approval_id}/decision",
                headers={"Authorization": f"Bearer {operator.token}"},
                json={"approve": verdict.approve, "note": verdict.comment})
        except httpx.HTTPError as exc:
            raise TransientError("gateway inaccesible") from exc
        if response.status_code == 409:
            return  # ya estaba resuelta, vencida o revocada: el caso leerá el estado real
        if response.status_code != 200:
            raise HTTPException(response.status_code, "el Gateway rechazó la decisión")


def operator_from(authenticate: Callable[[str], Person]) -> Callable:
    def dependency(authorization: str = Header(default="")) -> Operator:
        scheme, _, token = authorization.partition(" ")
        try:
            if scheme.lower() != "bearer":
                raise AuthError("falta el token")
            person = authenticate(token)
        except AuthError as exc:
            raise HTTPException(401, "no autorizado", {"WWW-Authenticate": "Bearer"}) from exc
        if "approver" not in person.roles:
            raise HTTPException(403, "se requiere el rol approver")
        return Operator(name=person.subject, token=token, customer_id=person.customer_id, roles=person.roles)

    return dependency


def create_app(supervisor: Supervisor, authenticate: Callable[[str], Person],
               decide: Callable[[str, Operator, Verdict], None]) -> FastAPI:
    app = FastAPI(title="Warrant · cola de aprobación")
    operator = operator_from(authenticate)
    store, audit = supervisor.store, supervisor.audit

    def case_or_404(case_id: str) -> dict:
        try:
            return store.get_case(case_id)
        except NotFound as exc:
            raise HTTPException(404, "caso no encontrado") from exc

    def view(case: dict) -> dict:
        operation = store.get_operation(f"refund:{case['order_id']}")
        mine = operation if operation and operation["case_id"] == case["id"] else {}
        return {
            "case_id": case["id"], "customer_id": case["customer_id"], "order_id": case["order_id"],
            "state": case["state"], "category": case["category"], "risk": case["risk"],
            "flags": case["flags"], "amount": str(mine.get("amount") or ""),
            "decision": store.get_step(case["id"], "decision"),
            "risk_reasons": (store.get_step(case["id"], "riesgo") or {}).get("reasons", []),
            "draft": case["message"] if case["message_status"] == "borrador" else None,
        }

    @app.get("/queue")
    def queue(_: Operator = Depends(operator)) -> dict:
        return {
            "approvals": [view(c) for c in store.list_cases(state=CaseState.AWAITING_APPROVAL)],
            "drafts": [view(c) for c in store.list_cases(message_status="borrador")],
            "escalated": [view(c) for c in store.list_cases(state=CaseState.ESCALATED)],
        }

    def person_grant(case: dict, who: Operator, scope: str) -> Grant:
        return Grant(subject=case["customer_id"], audience="approvals", scopes=frozenset({scope}),
                     actors=(who.name,), expires_at=0, token_id="")

    @app.post("/queue/{case_id}/decision")
    def decision(case_id: str, verdict: Verdict, who: Operator = Depends(operator)) -> dict:
        case = case_or_404(case_id)
        if case["state"] != CaseState.AWAITING_APPROVAL:
            raise HTTPException(409, "el caso no espera aprobación")
        if who.customer_id == case["customer_id"]:
            raise HTTPException(403, "nadie aprueba su propio reembolso")
        approval_id = store.get_operation(f"refund:{case['order_id']}")["approval_id"]
        try:
            decide(approval_id, who, verdict)
        except TransientError as exc:
            raise HTTPException(503, "gateway inaccesible") from exc
        audit.record(case_id, "aprobacion.operador", person_grant(case, who, "aprobacion:decidir"),
                     "aprobado" if verdict.approve else "rechazado",
                     {"approval_id": approval_id, "comment": verdict.comment})
        return {"state": supervisor.settle_approval(case_id, who.name)}

    @app.post("/queue/{case_id}/message")
    def release(case_id: str, who: Operator = Depends(operator)) -> dict:
        case = case_or_404(case_id)
        if case["message_status"] != "borrador":
            raise HTTPException(409, "no hay borrador pendiente")
        store.annotate(case_id, message_status="enviado")
        audit.record(case_id, "mensaje.aprobado", person_grant(case, who, "mensaje:aprobar"))
        return {"message_status": "enviado"}

    @app.post("/queue/{case_id}/revoke")
    def revoke(case_id: str, body: Revocation, who: Operator = Depends(operator)) -> dict:
        if "operator" not in who.roles:
            raise HTTPException(403, "se requiere el rol operator")
        case_or_404(case_id)

        def reject(approval_id: str) -> None:
            decide(approval_id, who, Verdict(approve=False, comment=body.reason))

        try:
            supervisor.revoke(case_id, who.name, body.reason, reject)
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except TransientError as exc:
            raise HTTPException(503, "gateway inaccesible") from exc
        return {"state": CaseState.REVOKED}

    @app.get("/metrics", response_class=PlainTextResponse)
    def prometheus() -> str:  # solo agregados, sin identificadores
        return render(supervisor)

    @app.get("/", response_class=HTMLResponse)
    def page() -> str:
        return PAGE

    return app


# Todo se escribe con textContent: nada del caso se interpreta como HTML.
PAGE = """<!doctype html><meta charset="utf-8"><title>Warrant · aprobaciones</title>
<style>body{font:15px system-ui;max-width:52rem;margin:2rem auto;padding:0 1rem}pre{background:#f4f4f4;padding:.6rem;white-space:pre-wrap}input{width:100%}</style>
<h1>Cola de aprobación</h1><p>Token de operador (Keycloak):<input id="t" type="password"></p>
<button id="load">Cargar</button><div id="out"></div>
<script>
const $=id=>document.getElementById(id), auth=()=>({Authorization:"Bearer "+$("t").value,"Content-Type":"application/json"});
function add(tag,text){const e=document.createElement(tag);e.textContent=text;$("out").append(e);return e}
function button(label,fn){add("button",label).onclick=async()=>{const r=await fn();if(!r.ok)alert("Error "+r.status);load()}}
async function load(){
  const r=await fetch("/queue",{headers:auth()});$("out").textContent="";
  if(!r.ok){add("p","Error "+r.status);return}
  const q=await r.json();
  for(const [name,title] of [["approvals","Pendientes de aprobación"],["drafts","Mensajes por revisar"],["escalated","Escalados"]]){
    add("h2",title+" ("+q[name].length+")");
    for(const c of q[name]){
      add("pre",JSON.stringify(c,null,2));
      const post=(path,body)=>fetch("/queue/"+encodeURIComponent(c.case_id)+path,{method:"POST",headers:auth(),body});
      if(name==="approvals")for(const ok of [true,false])button(ok?"Aprobar":"Rechazar",()=>{const comment=prompt("Comentario")||"";return post("/decision",JSON.stringify({approve:ok,comment}))});
      if(name==="drafts")button("Aprobar mensaje",()=>post("/message"));
    }
  }
}
$("load").onclick=load;
</script>"""
