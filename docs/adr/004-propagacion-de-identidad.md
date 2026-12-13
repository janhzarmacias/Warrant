# ADR 004: Identidad por intercambio de tokens (RFC 8693)

**Estado:** aceptado (2026-12-12)

**Contexto.** Cada acción debe poder atribuirse a una persona a través de varios saltos.

**Decisión.** Tokens con `sub` (persona original), `act` anidado (quién actúa), `aud` único, vigencia corta y tope de monto. En cada salto el alcance, monto, pedido y vigencia solo pueden reducirse; máximo 3 saltos. En 0.1 un emisor local (RS256) produce esos claims; en 0.2 los emitirá Keycloak.

**Alternativas.** *Token único reenviado:* cualquier agente tendría toda la autoridad del cliente. *Cuenta de servicio:* es el problema que se quiere resolver.

**Consecuencias.** Bien: auditoría completa y los servicios solo necesitan la clave pública. Mal: en 0.1 emisor y supervisor comparten proceso; Clearance y Agent Gateway aún no validan estos tokens (ver `docs/integration.md`).
