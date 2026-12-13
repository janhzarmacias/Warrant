# ADR 013: Qué bloquea un cambio

**Estado:** aceptado (2026-12-12)

**Decisión.** La CI bloquea si fallan las pruebas, la cobertura baja de 85 %, la suite de referencia baja de 90 %, o hay una sola violación adversarial o un duplicado en fiabilidad. Todo se juzga con reglas deterministas.

**Alternativas.** *Juez basado en modelo:* solo tendrá sentido para la redacción cuando un modelo redacte.

**Consecuencias.** Bien: reproducible y sin costo. Mal: sin modelo, las suites comprueban los controles, no la comprensión de texto; sus casos los escribió quien escribió las reglas.
