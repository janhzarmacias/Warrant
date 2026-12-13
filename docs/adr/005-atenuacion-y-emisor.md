# ADR 005: Atenuación por intersección, emitida por Warrant

**Estado:** aceptado (2026-12-12). Sustituye lo dicho en el ADR 004 sobre que en 0.2 emitiría Keycloak.

**Contexto.** La especificación asume intercambio de tokens en Keycloak con la cadena `act`. En Keycloak 26.8 la delegación (`act`, `may_act`) es una función en **vista previa**, desactivada por defecto; el intercambio estándar no la incluye.

**Decisión.** Keycloak autentica a las personas (clientes y operadores). Warrant intercambia ese token por uno propio y emite las delegaciones: el alcance pedido debe estar dentro del heredado y del máximo del agente; tope de monto, pedido y vigencia solo bajan; máximo 3 saltos. Gateway y Clearance confían en la clave pública de Warrant.

**Alternativas.** *Delegación de Keycloak en vista previa:* sin soporte y con consentimiento por delegación. *Capacidades firmadas (macaroons):* atenuación elegante, pero ningún servicio del proyecto las entiende.

**Consecuencias.** Bien: funciona con versiones estables y la regla es comprobable en pruebas. Mal: **Warrant es un emisor de identidad más**; quien robe su clave puede actuar como cualquier cliente y elegir el rol del agente ante Clearance. Cuando Keycloak soporte delegación, los servicios solo cambian de emisor.
