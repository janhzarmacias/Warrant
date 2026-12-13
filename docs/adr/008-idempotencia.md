# ADR 008: Idempotencia en Warrant, con escalado ante la duda

**Estado:** aceptado (2026-12-12)

**Contexto.** Agent Gateway v0.2 no admite clave de idempotencia.

**Decisión.** Antes de llamar, se reserva una fila única por pedido (`refund:<pedido>`). Solo se reintenta cuando es seguro que no hubo efectos (sin conexión o 429). Si hubo una caída o una respuesta ambigua, **no se reintenta**: el caso pasa a una persona y el pedido queda bloqueado.

**Alternativas.** *Reintentar y confiar:* paga dos veces. *Idempotencia en el Gateway* (preferible): requiere cambiarlo; `operation_key` ya viaja en los argumentos.

**Consecuencias.** Bien: nunca se duplica desde Warrant. Mal: algunos casos que no se pagaron acaban en manos de una persona, y liberar el bloqueo es hoy manual. Un reembolso parcial bloquea otros sobre el mismo pedido.
