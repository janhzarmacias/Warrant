# ADR 011: El texto del cliente es un dato aislado

**Estado:** aceptado (2026-12-12)

**Decisión.** El texto solo entra en Triage (clasificación) y en la detección de Riesgo. Comunicación y el Gateway no lo reciben. Una heurística marca instrucciones sospechosas y obliga a revisión humana.

**Alternativas.** *Filtrar o reescribir el texto:* se evade y destruye evidencia. *Modelo clasificador:* otra superficie inyectable; puede añadirse como señal, nunca como control.

**Consecuencias.** Bien: la seguridad no depende de detectar el ataque. Mal: la heurística tiene falsos negativos y positivos; un ataque no detectado sigue los umbrales normales.
