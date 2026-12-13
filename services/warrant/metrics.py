"""Métricas en formato Prometheus, calculadas desde la base (RF-17). Solo agregados."""

from __future__ import annotations

import json
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime

from .store import agent_runs, case_steps, cases, operations

_audit_cache: dict[int, tuple[float, int]] = {}


def quantile(values: list[float], q: float) -> float:
    """Método del rango más cercano: el valor bajo el cual está la fracción `q`."""
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(0, min(len(ordered) - 1, int(-(-q * len(ordered) // 1)) - 1))]


def _seconds(start: str, end: str) -> float:
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()


def _intact(supervisor) -> int:
    """Verificar recorre todo el registro: se hace como mucho cada 30 s."""
    cached = _audit_cache.get(id(supervisor))
    if cached is None or time.monotonic() - cached[0] > 30:
        cached = _audit_cache[id(supervisor)] = (time.monotonic(), int(supervisor.audit.verify()[0]))
    return cached[1]


def render(supervisor) -> str:
    store = supervisor.store
    all_cases, runs = store.rows(cases), store.rows(agent_runs)
    out: list[str] = []

    def metric(name: str, kind: str, help_text: str, samples: list[tuple[dict, float]]) -> None:
        out.append(f"# HELP {name} {help_text}")
        out.append(f"# TYPE {name} {kind}")
        for labels, value in samples:
            tag = ",".join(f'{k}="{v}"' for k, v in labels.items())
            out.append(f"{name}{{{tag}}} {float(value):.6f}" if tag else f"{name} {float(value):.6f}")

    states = Counter(c["state"] for c in all_cases)
    metric("warrant_cases", "gauge", "Casos por estado.", [({"state": s}, n) for s, n in sorted(states.items())])
    metric("warrant_cases_total", "counter", "Casos creados.", [({}, len(all_cases))])

    decisions: Counter = Counter()
    for step in store.rows(case_steps):
        if step["step"] == "decision":
            decisions[json.loads(step["output"])["outcome"]] += 1
    metric("warrant_decisions_total", "counter", "Decisiones de política por resultado.",
           [({"outcome": o}, n) for o, n in sorted(decisions.items())] or [({"outcome": "denegado"}, 0)])

    by_agent: dict[str, list[dict]] = defaultdict(list)
    for run in runs:
        by_agent[run["agent"]].append(run)
    agents = sorted(by_agent)
    metric("warrant_agent_runs_total", "counter", "Invocaciones por agente y resultado.",
           [({"agent": a, "result": r}, n) for a in agents
            for r, n in sorted(Counter(x["result"] for x in by_agent[a]).items())])
    metric("warrant_agent_retries_total", "counter", "Reintentos por agente.",
           [({"agent": a}, sum(x["attempt"] > 1 for x in by_agent[a])) for a in agents])
    metric("warrant_agent_latency_seconds", "gauge", "Latencia por agente (últimas 1000 invocaciones).",
           [({"agent": a, "quantile": q}, quantile([float(x["duration_ms"]) / 1000 for x in by_agent[a][-1000:]], q))
            for a in agents for q in (0.5, 0.95)])
    metric("warrant_agent_cost_usd_total", "counter", "Costo estimado por agente.",
           [({"agent": a}, sum(float(x["cost_usd"]) for x in by_agent[a])) for a in agents])

    costs = [float(c["cost_usd"]) for c in all_cases]
    metric("warrant_case_cost_usd_avg", "gauge", "Costo medio por caso.",
           [({}, sum(costs) / len(costs) if costs else 0)])
    approved = {s["case_id"] for s in store.rows(case_steps)
                if s["step"] == "decision" and json.loads(s["output"])["outcome"] != "automatico"}
    automatic = [_seconds(c["created_at"], c["closed_at"]) for c in all_cases
                 if c["state"] == "cerrado_reembolsado" and c["closed_at"] and c["id"] not in approved]
    metric("warrant_case_duration_seconds", "gauge", "Duración de casos de ruta automática.",
           [({"quantile": q}, quantile(automatic, q)) for q in (0.5, 0.95)])
    closed = states["cerrado_reembolsado"] + states["cerrado_denegado"] + states["escalado"]
    metric("warrant_escalation_ratio", "gauge", "Casos cerrados que pasaron a una persona.",
           [({}, states["escalado"] / closed if closed else 0)])
    over = sum(c["calls"] > supervisor.budget.max_calls or c["cost_usd"] > supervisor.budget.max_cost_usd
               for c in all_cases)
    metric("warrant_budget_exceeded_total", "counter", "Casos que superaron el presupuesto.", [({}, over)])

    pending = [o for o in store.rows(operations) if o["status"] == "pendiente"]
    now = datetime.now(UTC).isoformat()
    metric("warrant_pending_approvals", "gauge", "Aprobaciones pendientes.", [({}, len(pending))])
    metric("warrant_oldest_pending_approval_seconds", "gauge", "Antigüedad de la aprobación más vieja.",
           [({}, max((_seconds(o["updated_at"], now) for o in pending), default=0))])
    metric("warrant_audit_intact", "gauge", "1 si la cadena de auditoría verifica.", [({}, _intact(supervisor))])
    return "\n".join(out) + "\n"
