# ADR 010: Umbrales de monto y riesgo

**Estado:** aceptado (2026-12-12)

**Decisión.** Aprueba una persona entre 25 y 100 USD o con riesgo medio; sobre 100 USD escala; riesgo alto deniega y revisa. El riesgo sale de reglas en `policies/risk.yaml`. El operador aprueba con su identidad de Keycloak, que la cola reenvía al Gateway, y nadie aprueba su propio reembolso.

**Alternativas.** *Revisar siempre:* no escala. *Muestreo:* no evita el pago incorrecto, lo descubre después. *Puntuación de un modelo:* manipulable y difícil de explicar.

**Consecuencias.** Bien: cada motivo es legible. Mal: las señales son pocas y los puntos, inventados para el escenario. La comprobación de "no aprobarse a sí mismo" vive en la cola: el Gateway compara identificadores de Keycloak con identificadores de cliente y no la detectaría.
