"""Prueba con un modelo de Microsoft Foundry iniciando sesión en el navegador: sin clave y sin `.env`.

    pip install -e ".[foundry]"
    python scripts/try_foundry.py

No se guarda nada: la dirección y el token viven solo mientras dura el proceso. Su cuenta necesita un
rol de inferencia en el recurso ("Cognitive Services User" o "Foundry User"); Owner no basta.
Si su organización rechaza el inicio de sesión, puede teclear una clave del recurso: no se muestra.
Envía a su modelo 80 reclamos sintéticos (evals/datasets/triage_final.jsonl) y resuelve un caso.
"""
import json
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


def preflight(model: ChatModel) -> None:
    try:
        model.json("Responde ok=true.", "hola", {"ok": {"type": "boolean"}})
    except ModelError as exc:
        hints = {"401": "clave incorrecta, o su cuenta sin rol de inferencia (puede tardar 5 minutos en aplicarse)",
                 "403": "acceso denegado por el recurso", "404": "revise el nombre de la implementación",
                 "400": "el modelo rechazó la petición (¿admite salidas estructuradas?)"}
        status = str(exc).split()[-1]
        raise SystemExit(f"No se pudo usar el modelo: {exc}. {hints.get(status, '')}\n"
                         f"Motivo según Azure: {exc.detail or 'no lo indicó'}") from exc


def evaluate(model: ChatModel) -> None:
    path = root() / "evals" / "datasets" / "triage_final.jsonl"
    cases = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    for name, agent in [("reglas", TriageAgent()), (model.name, ModelTriage(model))]:
        hits, risky, times = 0, 0, []
        with metered() as used:
            for case in cases:
                started = time.perf_counter()
                got = agent.run(case["text"]).category.value
                times.append(time.perf_counter() - started)
                hits += got == case["category"]
                risky += got != "otro" and got != case["category"]
        print(f"{name}: {hits}/{len(cases)} ({hits / len(cases):.0%}) · mal enviados a reembolso: {risky}"
              f" · p50 {statistics.median(times) * 1000:.0f} ms · {used.input_tokens}+{used.output_tokens} tokens"
              f" · llamadas fallidas (usaron reglas): {used.failures}")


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


def signed_in_model(url: str, name: str, providers: list) -> ChatModel:
    """El primer ámbito que el recurso acepte; si ninguno, explica el último rechazo."""
    for provider in providers[:-1]:
        model = ChatModel(url, "", name, timeout=60, token=provider)
        try:
            model.json("Responde ok=true.", "hola", {"ok": {"type": "boolean"}})
            return model
        except ModelError as exc:
            if not str(exc).endswith(("401", "403")):
                break
    return ChatModel(url, "", name, timeout=60, token=providers[-1])


def ask(question: str) -> str:
    """Repite si se envía vacío (p. ej., un Enter que sobra al elegir cuenta)."""
    while not (answer := input(question).strip()):
        pass
    return answer


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    url = base_url(ask("Dirección del recurso de Foundry (https://...): "))
    name = ask("Nombre de la implementación (deployment): ")
    ready = os.environ.get("FOUNDRY_TOKEN", "")  # lo pone try_foundry.ps1 solo para este proceso
    key = "" if ready else getpass("Clave del recurso (opcional; Enter para iniciar sesión en el navegador): ").strip()
    if ready:
        model = ChatModel(url, "", name, timeout=60, token=lambda: ready)
    elif key:
        model = ChatModel(url, key, name, timeout=60)
    else:
        providers = sign_in(input("Id del inquilino (Enter para el predeterminado): ").strip())
        model = signed_in_model(url, name, providers)
    preflight(model)
    evaluate(model)
    one_case(model)

if __name__ == "__main__":
    main()
