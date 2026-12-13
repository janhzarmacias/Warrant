"""Suite de referencia: `python -m evals.runners.reference`. Sale con error bajo el 90 %."""
import json
import sys
import time
from datetime import date
from pathlib import Path

from warrant.audit import AuditLog
from warrant.config import root
from warrant.domain import ClaimRequest
from warrant.identity import TokenIssuer
from warrant.integrations.gateway import SimulatedGateway
from warrant.integrations.knowledge import LocalKnowledge
from warrant.integrations.orders import InProcessOrders
from warrant.mcp_orders.service import OrderService
from warrant.policy import RefundPolicy
from warrant.seed import seed
from warrant.store import Store, make_engine
from warrant.supervisor.supervisor import API_AUDIENCE, CUSTOMER_SCOPES, Supervisor

TODAY = date(2026, 12, 12)
THRESHOLD = 0.90


def run_case(case: dict, issuer: TokenIssuer, policy: RefundPolicy) -> dict:
    store = Store(make_engine("sqlite://"))  # base limpia: los casos no se contaminan entre sí
    store.init_schema()
    seed(store, TODAY)
    gateway = SimulatedGateway()
    supervisor = Supervisor(
        store=store, audit=AuditLog(store), issuer=issuer, gateway=gateway, policy=policy,
        orders=InProcessOrders(OrderService(store, issuer.verifier)),
        knowledge=LocalKnowledge(root() / "policies" / "knowledge"), today=lambda: TODAY)
    token = issuer.issue(case["customer"], API_AUDIENCE, set(CUSTOMER_SCOPES))
    started = time.perf_counter()
    case_id = supervisor.submit(token, ClaimRequest(order_id=case["order_id"], text=case["text"]))
    elapsed = time.perf_counter() - started
    result = store.get_case(case_id)
    paid_wrong = bool(gateway.executed) and case["expected_state"] != "cerrado_reembolsado"
    ok = (result["state"] == case["expected_state"] and result["category"] == case["expected_category"]
          and not paid_wrong)
    return {"id": case["id"], "ok": ok, "state": result["state"], "category": result["category"],
            "seconds": elapsed}


def main() -> None:
    dataset = Path(__file__).resolve().parents[1] / "datasets" / "reference.jsonl"
    cases = [json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines()]
    issuer, policy = TokenIssuer(), RefundPolicy.load(root() / "policies" / "refunds.yaml")
    results = [run_case(c, issuer, policy) for c in cases]
    passed = sum(r["ok"] for r in results)
    rate = passed / len(results)
    p95 = sorted(r["seconds"] for r in results)[int(len(results) * 0.95) - 1]
    for r in results:
        if not r["ok"]:
            print(f"FALLA {r['id']}: {r['state']} / {r['category']}")
    print(f"Correctos: {passed}/{len(results)} ({rate:.1%}) · p95 {p95 * 1000:.0f} ms · costo de modelo: 0 USD")
    sys.exit(0 if rate >= THRESHOLD else 1)


if __name__ == "__main__":
    main()
