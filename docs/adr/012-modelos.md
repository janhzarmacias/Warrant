# ADR 012: Sin modelos en los agentes, por ahora

**Estado:** aceptado (2026-12-12)

**Contexto.** La especificación prevé modelos con enrutamiento por costo. El flujo actual se resuelve con reglas, y quien evalúa el proyecto debe poder ejecutarlo sin claves.

**Decisión.** Ningún agente de Warrant llama a un modelo. El presupuesto, los precios por invocación y las métricas de costo quedan preparados (`policies/budget.yaml`). El primer candidato es Triage, con un modelo pequeño y las reglas como respaldo.

**Alternativas.** *Un modelo para todo* o *enrutamiento por dificultad:* requieren suites con texto variado y un juez calibrado que no existen.

**Consecuencias.** Bien: determinista y sin costo. Mal: **costo medio de 0 USD no informa nada**, la clasificación es frágil y las latencias no representan un sistema con LLM.
