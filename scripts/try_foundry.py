"""Prueba con un modelo de Microsoft Foundry iniciando sesión en el navegador: sin clave y sin `.env`.

    pip install -e ".[foundry]"
    python scripts/try_foundry.py

No se guarda nada: la dirección y el token viven solo mientras dura el proceso. Su cuenta necesita un
rol de inferencia en el recurso ("Cognitive Services User" o "Foundry User"); Owner no basta.
Si su organización rechaza el inicio de sesión, puede teclear una clave del recurso: no se muestra.
Envía a su modelo 160 reclamos sintéticos (dos conjuntos de evals/datasets/), muestra sus errores y resuelve un caso.
"""
import json
import logging
import os
import statistics
import sys
import time
from getpass import getpass

from warrant.agents.model_agents import ModelTriage
from warrant.agents.triage import TriageAgent
from warrant.config import root
from warrant.demo import build
from warrant.domain import ClaimRequest
from warrant.llm import ChatModel, ModelError, metered
from warrant.supervisor.supervisor import API_AUDIENCE, CUSTOMER_SCOPES

# Según el recurso, Microsoft pide un ámbito u otro.
SCOPES = ("https://ai.azure.com/.default", "https://cognitiveservices.azure.com/.default")


def base_url(address: str) -> str:
    """Acepta la dirección del recurso o del proyecto y la lleva a la API compatible con OpenAI."""
    address = address.strip().rstrip("/")
    if not address.startswith("https://"):
        raise SystemExit("La dirección debe empezar por https://")
    host = address.split("/")[2]
    if not host.endswith((".openai.azure.com", ".services.ai.azure.com", ".cognitiveservices.azure.com")):
        raise SystemExit(f"'{host}' no parece un recurso de Azure: no se le envía su token.")
    return f"https://{host}/openai/v1"


def evaluate(model: ChatModel) -> None:
    for dataset in ("triage_holdout.jsonl", "triage_final.jsonl"):
        path = root() / "evals" / "datasets" / dataset
        cases = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        print(f"\n== {len(cases)} reclamos de {dataset}")
        for name, agent in [("reglas", TriageAgent()), (model.name, ModelTriage(model))]:
            results, times = [], []
            with metered() as used:
                for case in cases:
                    started = time.perf_counter()
                    results.append((case, agent.run(case["text"])))
                    times.append(time.perf_counter() - started)
            hits = sum(r.category.value == c["category"] for c, r in results)
            wrong = [(c, r) for c, r in results if r.category.value != "otro" and r.category.value != c["category"]]
            alone = [(c, r) for c, r in results if r.category.value != "otro" and r.confirmed]
            valid = sum(c["category"] != "otro" for c in cases)
            print(f"{name}: {hits}/{len(cases)} ({hits / len(cases):.0%}) · mal enviados a reembolso: {len(wrong)}"
                  f" · se pagarían sin persona: {sum(r.category.value == c['category'] for c, r in alone)}/{valid}"
                  f" válidos y {sum(r.category.value != c['category'] for c, r in alone)} erróneos"
                  f" · p50 {statistics.median(times) * 1000:.0f} ms"
                  f" · {used.input_tokens}+{used.output_tokens} tokens · llamadas fallidas: {used.failures}")
            if name == model.name:
                for case, result in results:
                    if result.category.value != case["category"]:
                        print(f"   esperado {case['category']}, dijo {result.category.value}: {case['text']}")


def one_case(model: ChatModel) -> None:
    supervisor, gateway = build(model)
    text = "La pantalla no enciende desde que abrí la caja."
    token = supervisor.issuer.issue("CLI-001", API_AUDIENCE, set(CUSTOMER_SCOPES))
    case = supervisor.store.get_case(supervisor.submit(token, ClaimRequest(order_id="PED-001-01", text=text)))
    print(f"\nCaso: {text}\n  {case['category']} · {case['state']} · pagos simulados: {len(gateway.executed)}"
          f"\n  Respuesta: {case['message']}")


def sign_in(tenant: str):
    """Devuelve, para cada ámbito, una función que entrega el token. El navegador se abre una vez."""
    try:
        from azure.core.exceptions import ClientAuthenticationError
        from azure.identity import InteractiveBrowserCredential, get_bearer_token_provider
    except ImportError:
        raise SystemExit('Falta azure-identity: pip install -e ".[foundry]"') from None
    credential = InteractiveBrowserCredential(**({"tenant_id": tenant} if tenant else {}))
    print("Se abrirá el navegador para iniciar sesión...")
    providers = [get_bearer_token_provider(credential, scope) for scope in SCOPES]
    try:
        providers[0]()  # inicia sesión ahora, antes de llamar al modelo
    except ClientAuthenticationError as exc:
        raise SystemExit(
            f"No se pudo iniciar sesión: {str(exc).splitlines()[0]}\n"
            "La página del navegador suele mostrar un código AADSTS con el motivo.\n"
            "Alternativa: vuelva a ejecutar y teclee la clave del recurso cuando se la pida.") from None
    return providers


def routes(address: str) -> list[str]:
    """Primero el proyecto, si la dirección lo trae (el permiso suele estar ahí); después el recurso."""
    resource = base_url(address)
    parts = address.strip().rstrip("/").split("/")
    if "projects" in parts[3:] and parts.index("projects") + 1 < len(parts):
        project = parts[parts.index("projects") + 1]
        return [resource.replace("/openai/v1", f"/api/projects/{project}/openai/v1"), resource]
    return [resource]


def connect(address: str, name: str, credentials: list[dict]) -> ChatModel:
    """La primera combinación de ruta, API y credencial que responda. Si ninguna, dice qué contestó cada una."""
    attempts = []
    for url in routes(address):
        for api in ("chat", "responses"):
            for credential in credentials:
                model = ChatModel(url, name=name, timeout=60, api=api, **credential)
                try:
                    model.json("Responde ok=true.", "hola", {"ok": {"type": "boolean"}})
                except ModelError as exc:
                    where = "proyecto" if "/api/projects/" in url else "recurso"
                    attempts.append(f"  {where} · {api}: {exc} {exc.detail}".rstrip())
                    continue
                print(f"Conectado por el {'proyecto' if '/api/projects/' in url else 'recurso'} (API {api}).")
                return model
    raise SystemExit("No se pudo usar el modelo. Lo que respondió cada intento:\n" + "\n".join(attempts))


def ask(question: str) -> str:
    """Repite si se envía vacío (p. ej., un Enter que sobra al elegir cuenta)."""
    while not (answer := input(question).strip()):
        pass
    return answer


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    logging.getLogger("warrant.llm").setLevel(logging.ERROR)  # los intentos fallidos se resumen al final
    address = ask("Dirección del recurso o del proyecto de Foundry (https://...): ")
    base_url(address)  # se comprueba antes de pedir nada más
    name = ask("Nombre de la implementación (deployment): ")
    ready = os.environ.get("FOUNDRY_TOKEN", "")  # lo pone try_foundry.ps1 solo para este proceso
    key = "" if ready else getpass("Clave del recurso (opcional; Enter para iniciar sesión en el navegador): ").strip()
    if ready:
        credentials = [{"api_key": "", "token": lambda: ready}]
    elif key:
        credentials = [{"api_key": key}]
    else:
        providers = sign_in(input("Id del inquilino (Enter para el predeterminado): ").strip())
        credentials = [{"api_key": "", "token": provider} for provider in providers]
    model = connect(address, name, credentials)
    evaluate(model)
    one_case(model)

if __name__ == "__main__":
    main()
