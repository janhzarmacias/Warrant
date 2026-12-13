"""Humo de extremo a extremo con la API y el servidor MCP como procesos reales: `python scripts/smoke.py`."""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def wait(url: str) -> None:
    for _ in range(100):
        try:
            httpx.get(url, timeout=1)
            return
        except httpx.HTTPError:
            time.sleep(0.2)
    raise SystemExit(f"no arrancó: {url}")


def stop(process: subprocess.Popen) -> None:
    """En Windows el python del venv es un lanzador: hay que cerrar también a su hijo."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)
    else:
        process.terminate()


def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        env = {**os.environ, "DATABASE_URL": f"sqlite:///{Path(tmp, 'w.db').as_posix()}",
               "WARRANT_KEY_FILE": str(Path(tmp, "k.pem")), "WARRANT_ROOT": str(ROOT),
               "ORDERS_MCP_URL": "http://127.0.0.1:19001/mcp", "WARRANT_DEMO_LOGIN": "1", "PORT": "19001"}
        subprocess.run([sys.executable, "-m", "warrant.seed"], env=env, check=True)
        processes = [
            subprocess.Popen([sys.executable, "-m", "warrant.mcp_orders"], env=env),
            subprocess.Popen([sys.executable, "-m", "uvicorn", "--factory", "warrant.api.app:create_app",
                              "--port", "19000", "--log-level", "warning"], env=env),
        ]
        try:
            wait("http://127.0.0.1:19000/healthz")
            wait("http://127.0.0.1:19001/mcp")
            with httpx.Client(base_url="http://127.0.0.1:19000", timeout=30) as api:
                token = api.post("/demo/token", json={"customer_id": "CLI-001"}).json()["access_token"]
                api.headers["Authorization"] = f"Bearer {token}"
                case = api.post("/cases", json={"order_id": "PED-001-01", "text": "Llegó dañado"}).json()
                audit = api.get(f"/cases/{case['id']}/audit").json()
            print(case["state"], "· eventos:", len(audit["events"]), "· íntegra:", audit["intact"])
            if case["state"] != "cerrado_reembolsado" or not audit["intact"]:
                raise SystemExit(1)
        finally:
            for process in processes:
                stop(process)
            for process in processes:
                process.wait(10)


if __name__ == "__main__":
    main()
