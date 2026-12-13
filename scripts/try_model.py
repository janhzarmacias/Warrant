"""Un caso completo con su modelo: `python scripts/try_model.py "texto del reclamo"`."""
import sys

from warrant.config import root
from warrant.demo import build
from warrant.domain import ClaimRequest
from warrant.llm import ChatModel, load_env
from warrant.store import agent_runs
from warrant.supervisor.supervisor import API_AUDIENCE, CUSTOMER_SCOPES


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    load_env(root() / ".env")
    model = ChatModel.from_env()
    if model is None:
        raise SystemExit("Falta configurar el modelo: copie .env.example como .env y complételo.")
    supervisor, gateway = build(model)
    text = sys.argv[1] if len(sys.argv) > 1 else "La pantalla no enciende desde que abrí la caja."
    token = supervisor.issuer.issue("CLI-001", API_AUDIENCE, set(CUSTOMER_SCOPES))
    case_id = supervisor.submit(token, ClaimRequest(order_id="PED-001-01", text=text))
    case = supervisor.store.get_case(case_id)
    print(f"Reclamo: {text}\nCategoría: {case['category']} · riesgo: {case['risk']} {case['flags'] or ''}")
    print(f"Estado: {case['state']} · pagos simulados: {len(gateway.executed)}\nRespuesta: {case['message']}")
    print(f"Costo del caso: {case['cost_usd']} USD con {model.name}")
    for run in supervisor.store.rows(agent_runs):
        print(f"  {run['agent']:<13} {float(run['duration_ms']):8.0f} ms  {run['cost_usd']} USD")


if __name__ == "__main__":
    main()
