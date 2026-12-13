"""Comprueba la demo de Docker ya levantada: `python scripts/compose_check.py`.

Usa PostgreSQL, el servidor MCP y Agent Gateway reales. Necesita datos recién cargados.
"""

import subprocess
from pathlib import Path

import httpx

COMPOSE = ["docker", "compose", "-f", str(Path(__file__).resolve().parents[1] / "deploy/compose/docker-compose.yml")]
API, GATEWAY = "http://127.0.0.1:9000", "http://127.0.0.1:8080"
ADMIN = {"Authorization": "Bearer admin-solo-demo"}  # credencial de demo del compose


def check(label: str, condition: bool, detail: str = "") -> None:
    print(("OK   " if condition else "FALLA"), label, detail)
    if not condition:
        raise SystemExit(1)


def compose(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([*COMPOSE, *args], capture_output=True, text=True, check=False)


def client() -> httpx.Client:
    token = httpx.post(f"{API}/demo/token", json={"customer_id": "CLI-001"}).json()["access_token"]
    return httpx.Client(base_url=API, timeout=60, headers={"Authorization": f"Bearer {token}"})


def main() -> None:
    with client() as api:
        def claim(order: str, text: str) -> dict:
            return api.post("/cases", json={"order_id": order, "text": text}).json()

        auto = claim("PED-001-01", "Llegó dañado")
        check("reembolso automático", auto["state"] == "cerrado_reembolsado", auto["state"])
        large = claim("PED-001-03", "Está defectuoso")
        check("monto alto escala", large["state"] == "escalado", large["state"])
        pending = claim("PED-001-02", "Me llegó roto")
        check("monto medio espera aprobación", pending["state"] == "esperando_aprobacion", pending["state"])

        compose("restart", "api")
        compose("up", "-d", "--wait", "api")

    with client() as api:  # la clave está en un volumen: el caso sigue siendo del mismo cliente
        resumed = api.post(f"/cases/{pending['id']}/resume").json()
        check("el caso sobrevive al reinicio", resumed["state"] == "esperando_aprobacion", resumed["state"])
        waiting = httpx.get(f"{GATEWAY}/v1/approvals", headers=ADMIN).json()["pending"]
        check("una sola aprobación pendiente", len(waiting) == 1, str(len(waiting)))
        httpx.post(f"{GATEWAY}/v1/approvals/{waiting[0]['approval_id']}/decision", headers=ADMIN,
                   json={"approve": True, "approver": "operador"}).raise_for_status()
        resumed = api.post(f"/cases/{pending['id']}/resume").json()
        check("aprobado y cerrado", resumed["state"] == "cerrado_reembolsado", resumed["state"])
        audit = api.get(f"/cases/{pending['id']}/audit").json()
        check("auditoría íntegra", audit["intact"], f"{len(audit['events'])} eventos")

    check("auditoría del Gateway", httpx.get(f"{GATEWAY}/v1/audit/verify", headers=ADMIN).json()["ok"])
    for statement in ("UPDATE audit_events SET result='x'", "DELETE FROM audit_events", "TRUNCATE audit_events"):
        done = compose("exec", "-T", "db", "psql", "-U", "warrant", "-d", "warrant", "-v", "ON_ERROR_STOP=1",
                       "-c", statement)
        check(f"PostgreSQL rechaza {statement.split()[0]}", "solo anexar" in done.stderr)


if __name__ == "__main__":
    main()
