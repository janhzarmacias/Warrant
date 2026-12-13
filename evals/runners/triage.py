"""Triage con textos variados: `python -m evals.runners.triage`. Compara reglas y modelo.

Sin `MODEL_NAME` solo mide las reglas. Los textos los escribió quien programó: añada los suyos.
"""
import json
import statistics
import time
from pathlib import Path

from warrant.agents.model_agents import ModelTriage
from warrant.agents.triage import TriageAgent
from warrant.config import local_triage, root
from warrant.llm import ChatModel, load_env, metered


SETS = [("Textos que no se usaron para escribir las reglas", "triage_holdout.jsonl"),
        ("Textos usados para ajustar las reglas: su cifra no vale como medida", "triage_varied.jsonl")]


def measure(name: str, agent, cases: list[dict]) -> None:
    hits, wrong_refund, times = 0, 0, []
    with metered() as used:
        for case in cases:
            started = time.perf_counter()
            got = agent.run(case["text"]).category.value
            times.append(time.perf_counter() - started)
            hits += got == case["category"]
            # El error que importa: tratar como reembolsable algo que debía ver una persona.
            wrong_refund += case["category"] == "otro" and got != "otro"
            if got != case["category"]:
                print(f"  [{name}] esperado {case['category']}, obtuvo {got}: {case['text']}")
    print(f"{name}: {hits}/{len(cases)} ({hits / len(cases):.0%}) · 'otro' tratado como reembolsable: {wrong_refund}"
          f" · p50 {statistics.median(times) * 1000:.0f} ms · modelo: {used.calls} llamadas,"
          f" {used.failures} fallidas, {used.input_tokens}+{used.output_tokens} tokens, {used.cost_usd:.6f} USD")


def main() -> None:
    load_env(root() / ".env")
    model = ChatModel.from_env()
    similar = local_triage()
    for title, name in SETS:
        path = Path(__file__).resolve().parents[1] / "datasets" / name
        cases = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        print(f"== {title} ({name})")
        measure("reglas", TriageAgent(), cases)
        if similar is not None:
            measure("similitud", similar, cases)
        if model is not None:
            measure(f"modelo {model.name}", ModelTriage(model), cases)
    if model is None:
        print("modelo: no configurado (ver .env.example)")


if __name__ == "__main__":
    main()
