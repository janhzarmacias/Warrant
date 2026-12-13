"""Prueba de carga ligera (RNF-05, RNF-06, RNF-09): `python scripts/loadtest.py`.

Requiere la demo levantada con `SEED_CUSTOMERS=60 WARRANT_DEMO_LOGIN=1` y datos recién cargados.
Son 40 casos porque el Gateway limita al agente a 60 llamadas por minuto.
"""
import json
import platform
import statistics
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import httpx

from_root = Path(__file__).resolve().parents[1]
API, APPROVALS, JAEGER = "http://127.0.0.1:9000", "http://127.0.0.1:9002", "http://127.0.0.1:16686"
CASES, CONCURRENCY = 40, 4


def p(values, q):
    ordered = sorted(values)
    return ordered[max(0, int(-(-q * len(ordered) // 1)) - 1)]


def one(number: int) -> tuple[float, str, str]:
    customer = f"CLI-{number:03d}"
    token = httpx.post(f"{API}/demo/token", json={"customer_id": customer}).raise_for_status().json()["access_token"]
    started = time.perf_counter()
    case = httpx.post(f"{API}/cases", headers={"Authorization": f"Bearer {token}"}, timeout=120,
                      json={"order_id": f"PED-{number:03d}-01", "text": "Llegó dañado"}).raise_for_status().json()
    return time.perf_counter() - started, case["state"], case["id"]


def main() -> None:
    started = time.perf_counter()
    with ThreadPoolExecutor(CONCURRENCY) as pool:
        results = list(pool.map(one, range(1, CASES + 1)))
    total = time.perf_counter() - started
    seconds = [r[0] for r in results]
    refunded = sum(r[1] == "cerrado_reembolsado" for r in results)

    time.sleep(8)  # las trazas se envían por lotes
    traces = httpx.get(f"{JAEGER}/api/traces", timeout=30, params={
        "service": "warrant-api", "limit": 200, "lookback": "5m"}).json()["data"]
    gateway = [s["duration"] / 1000 for t in traces for s in t["spans"] if s["operationName"] == "agente.reembolso"]
    cost = next(line.split()[-1] for line in httpx.get(f"{APPROVALS}/metrics").text.splitlines()
                if line.startswith("warrant_case_cost_usd_avg "))
    report = {
        "date": date.today().isoformat(), "cases": CASES, "concurrency": CONCURRENCY, "refunded": refunded,
        "p50_s": round(statistics.median(seconds), 3), "p95_s": round(p(seconds, 0.95), 3),
        "max_s": round(max(seconds), 3), "cases_per_s": round(CASES / total, 2),
        "gateway_p95_ms": round(p(gateway, 0.95), 1) if gateway else None, "gateway_samples": len(gateway),
        "cost_usd_per_case": float(cost), "machine": f"{platform.system()} {platform.machine()}, Docker local",
    }
    print(json.dumps(report, indent=2))
    (from_root / "docs" / "measurements.md").write_text(f"""# Mediciones (versión 0.3)

Generado por `scripts/loadtest.py` el {report['date']}: {CASES} casos de ruta automática, {CONCURRENCY} a la vez, \
{report['machine']}. {refunded} reembolsados.

| Métrica | Resultado | Meta |
|---|---|---|
| Caso automático, p50 | {report['p50_s']} s | — |
| Caso automático, p95 (RNF-05) | {report['p95_s']} s | < 20 s |
| Caso automático, máximo | {report['max_s']} s | — |
| Paso de reembolso con decisión del Gateway, p95 (RNF-06) | {report['gateway_p95_ms']} ms ({len(gateway)} muestras) | < 400 ms |
| Casos por segundo | {report['cases_per_s']} | — |
| Costo medio por caso (RNF-09) | {report['cost_usd_per_case']} USD | medido y publicado |

Sin modelos: estas latencias no dicen nada sobre un sistema con LLM. Es una prueba ligera en una sola \
máquina, no un ensayo de capacidad.
""", encoding="utf-8", newline="\n")
    ok = refunded == CASES and report["p95_s"] < 20 and (not gateway or report["gateway_p95_ms"] < 400)
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
