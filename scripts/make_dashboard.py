"""Genera el panel de Grafana: `python scripts/make_dashboard.py`."""
import json
from pathlib import Path

PANELS = [  # título, tipo, consulta, leyenda, unidad
    ("Casos por estado", "bargauge", "warrant_cases", "{{state}}", "short"),
    ("Casos por minuto", "timeseries", "rate(warrant_cases_total[5m]) * 60", "casos", "short"),
    ("Latencia p95 por agente", "timeseries", 'warrant_agent_latency_seconds{quantile="0.95"}', "{{agent}}", "s"),
    ("Latencia p50 por agente", "timeseries", 'warrant_agent_latency_seconds{quantile="0.5"}', "{{agent}}", "s"),
    ("Duración de la ruta automática", "timeseries", "warrant_case_duration_seconds", "p{{quantile}}", "s"),
    ("Costo medio por caso", "stat", "warrant_case_cost_usd_avg", "USD", "currencyUSD"),
    ("Costo por agente", "bargauge", "warrant_agent_cost_usd_total", "{{agent}}", "currencyUSD"),
    ("Tasa de escalamiento", "stat", "warrant_escalation_ratio", "escalados", "percentunit"),
    ("Decisiones por resultado", "bargauge", "warrant_decisions_total", "{{outcome}}", "short"),
    ("Reintentos y fallos", "timeseries",
     'sum by (agent) (warrant_agent_retries_total) or sum by (agent) (warrant_agent_runs_total{result="fallo"})',
     "{{agent}}", "short"),
    ("Casos sobre presupuesto", "stat", "warrant_budget_exceeded_total", "casos", "short"),
    ("Aprobación más antigua", "stat", "warrant_oldest_pending_approval_seconds", "espera", "s"),
    ("Auditoría íntegra (1 = sí)", "stat", "warrant_audit_intact", "cadena", "short"),
    ("Alertas activas", "stat", 'count(ALERTS{alertstate="firing"}) or vector(0)', "alertas", "short"),
]


def main() -> None:
    panels = [{
        "id": n + 1, "title": title, "type": kind, "datasource": {"type": "prometheus", "uid": "prom"},
        "gridPos": {"h": 7, "w": 12, "x": 12 * (n % 2), "y": 7 * (n // 2)},
        "fieldConfig": {"defaults": {"unit": unit}, "overrides": []},
        # barras y cifras muestran el valor actual: sin `instant` quedarían series que ya no existen
        "targets": [{"refId": "A", "expr": expr, "legendFormat": legend, "instant": kind != "timeseries",
                     "range": kind == "timeseries"}],
    } for n, (title, kind, expr, legend, unit) in enumerate(PANELS)]
    dashboard = {"uid": "warrant", "title": "Warrant", "refresh": "10s", "schemaVersion": 39,
                 "time": {"from": "now-1h", "to": "now"}, "panels": panels}
    path = Path(__file__).resolve().parents[1] / "deploy/observability/dashboards/warrant.json"
    path.write_text(json.dumps(dashboard, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
