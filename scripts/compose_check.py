"""Comprueba la demo de Docker ya levantada: `python scripts/compose_check.py`.

Usa Keycloak, PostgreSQL, el servidor MCP, la cola de aprobación y Agent Gateway reales.
Necesita datos recién cargados (`down -v` antes de `up`).
"""

import json
import subprocess
import time
from pathlib import Path

import httpx
import jwt

COMPOSE = ["docker", "compose", "-f", str(Path(__file__).resolve().parents[1] / "deploy/compose/docker-compose.yml")]
API, APPROVALS, GATEWAY = "http://127.0.0.1:9000", "http://127.0.0.1:9002", "http://127.0.0.1:8080"
KEYCLOAK = "http://localhost:8082/realms/warrant/protocol/openid-connect/token"
JAEGER = "http://127.0.0.1:16686"
PASSWORD = "demo-solo-local"  # usuarios de demo de deploy/keycloak/realm-warrant.json


def check(label: str, condition: bool, detail: str = "") -> None:
    print(("OK   " if condition else "FALLA"), label, detail)
    if not condition:
        raise SystemExit(1)


def compose(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([*COMPOSE, *args], capture_output=True, text=True, check=False)


def login(user: str) -> dict:
    data = {"grant_type": "password", "client_id": "warrant-cli", "username": user, "password": PASSWORD}
    token = httpx.post(KEYCLOAK, data=data, timeout=30).raise_for_status().json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def main() -> None:
    customer, operator = login("cliente1"), login("operador")

    def claim(order: str, text: str) -> dict:
        response = httpx.post(f"{API}/cases", json={"order_id": order, "text": text}, headers=customer, timeout=60)
        return response.raise_for_status().json()

    def case(case_id: str) -> dict:
        return httpx.get(f"{API}/cases/{case_id}", headers=customer).raise_for_status().json()

    auto = claim("PED-001-01", "Llegó dañado")
    check("reembolso automático", auto["state"] == "cerrado_reembolsado", auto["state"])
    pending = claim("PED-001-02", "Me llegó roto")
    check("monto medio espera aprobación", pending["state"] == "esperando_aprobacion", pending["state"])
    large = claim("PED-001-03", "Está defectuoso")
    check("monto alto escala", large["state"] == "escalado", large["state"])

    check("un cliente no entra a la cola", httpx.get(f"{APPROVALS}/queue", headers=customer).status_code == 403)
    compose("restart", "api", "approvals")
    for url in (f"{API}/healthz", f"{APPROVALS}/"):  # sin `up`: recrearía los contenedores sin sus variables
        for _ in range(60):
            try:
                httpx.get(url, timeout=2).raise_for_status()
                break
            except httpx.HTTPError:
                time.sleep(1)
    check("el caso sobrevive al reinicio", case(pending["id"])["state"] == "esperando_aprobacion")

    queue = httpx.get(f"{APPROVALS}/queue", headers=operator).raise_for_status().json()
    check("una sola aprobación en la cola", len(queue["approvals"]) == 1)
    decided = httpx.post(f"{APPROVALS}/queue/{pending['id']}/decision", headers=operator, timeout=60,
                         json={"approve": True, "comment": "foto verificada"}).raise_for_status().json()
    check("operador aprueba y el caso se cierra", decided["state"] == "cerrado_reembolsado", decided["state"])

    audit = httpx.get(f"{API}/cases/{pending['id']}/audit", headers=customer).raise_for_status().json()
    check("auditoría íntegra", audit["intact"], f"{len(audit['events'])} eventos")
    check("la auditoría nombra a quien aprobó",
          any(e["action"] == "aprobacion.operador" for e in audit["events"]))

    verify = httpx.get(f"{GATEWAY}/v1/audit/verify", headers=operator).raise_for_status().json()
    check("auditoría del Gateway", verify["ok"])
    approval_id = next(json.loads(e["detail"])["approval_id"] for e in audit["events"]
                       if e["action"] == "aprobacion.operador")
    approval = httpx.get(f"{GATEWAY}/v1/approvals/{approval_id}", headers=operator).raise_for_status().json()
    subject = jwt.decode(operator["Authorization"].split()[1], options={"verify_signature": False})["sub"]
    check("el Gateway registra al operador verificado de Keycloak", approval["approvers"] == [subject])

    wanted = {"caso", "supervisor", "agente.triage", "agente.pedidos", "agente.politica", "agente.riesgo",
              "agente.reembolso", "agente.comunicacion"}
    names: set = set()
    for _ in range(20):
        found = httpx.get(f"{JAEGER}/api/traces", params={
            "service": "warrant-api", "tags": f'{{"warrant.case_id":"{auto["id"]}"}}'}).json()["data"]
        names = {span["operationName"] for trace in found for span in trace["spans"]}
        if wanted <= names and len(found) == 1:
            break
        time.sleep(1)
    check("una traza por caso con todos los agentes", wanted <= names and len(found) == 1, str(wanted - names))

    logs = compose("logs", "--no-color", "api", "approvals", "mcp-orders", "gateway", "init").stdout
    leaked = [w for w in ("Llegó dañado", "Me llegó roto", "eyJhbGci", "A*** P***", PASSWORD) if w in logs]
    check("los registros no contienen texto del cliente, tokens ni contraseñas", not leaked, str(leaked))

    metrics = httpx.get(f"{APPROVALS}/metrics").text
    check("métricas publicadas", "warrant_audit_intact 1" in metrics)
    for _ in range(30):
        series = httpx.get("http://127.0.0.1:9090/api/v1/query", params={"query": "warrant_cases_total"})
        if series.json()["data"]["result"]:
            break
        time.sleep(2)
    check("Prometheus recoge las métricas", bool(series.json()["data"]["result"]))
    board = httpx.get("http://127.0.0.1:3000/api/dashboards/uid/warrant", timeout=30)
    check("Grafana tiene el panel", board.status_code == 200 and len(board.json()["dashboard"]["panels"]) == 14)

    revocable = claim("PED-001-06", "Me cobraron dos veces, cobro duplicado")
    if revocable["state"] != "esperando_aprobacion":  # monto bajo: se crea uno pendiente con otro cliente
        other = login("cliente2")
        revocable = httpx.post(f"{API}/cases", headers=other, timeout=60,
                               json={"order_id": "PED-002-02", "text": "Llegó roto"}).json()
    revoked = httpx.post(f"{APPROVALS}/queue/{revocable['id']}/revoke", headers=operator, timeout=60,
                         json={"reason": "comprobación de revocación"})
    check("un operador revoca un caso pendiente", revoked.status_code == 200, revoked.text[:120])

    for statement in ("UPDATE audit_events SET result='x'", "DELETE FROM audit_events", "TRUNCATE audit_events"):
        done = compose("exec", "-T", "db", "psql", "-U", "warrant", "-d", "warrant", "-v", "ON_ERROR_STOP=1",
                       "-c", statement)
        check(f"PostgreSQL rechaza {statement.split()[0]}", "solo anexar" in done.stderr)


if __name__ == "__main__":
    main()
