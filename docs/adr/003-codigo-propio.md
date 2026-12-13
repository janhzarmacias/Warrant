# ADR 003: Código propio, sin marco de agentes, y sin modelo en 0.1

**Estado:** aceptado (2026-12-12)

**Contexto.** El flujo es fijo y corto; lo importante es controlar qué recibe cada agente y qué puede hacer.

**Decisión.** Orquestación propia. Triage clasifica con reglas; Política delega la redacción en Clearance, que sí puede usar un modelo.

**Alternativas.** *Microsoft Agent Framework* o *LangGraph*: traen persistencia y orquestación, pero la identidad delegada y la idempotencia habría que construirlas igual, y ocultan el paso de tokens que este proyecto quiere mostrar.

**Consecuencias.** Bien: sin claves, sin costo, resultados reproducibles. Mal: el clasificador por reglas es frágil ante redacciones nuevas, y la suite de referencia **no mide calidad de un modelo**. El enrutamiento de modelos queda para el ADR 012.
