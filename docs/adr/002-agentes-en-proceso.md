# ADR 002: Agentes en un solo proceso en 0.1

**Estado:** aceptado (2026-12-12); revisar en 0.2

**Contexto.** La especificación describe cada agente como un servicio. En 0.1 ninguno usa un modelo ni escala por separado.

**Decisión.** Los agentes son clases en el proceso del supervisor, con contratos tipados (pydantic) y un token propio por paso, como si fueran remotos. El servidor MCP de pedidos, el Gateway y Clearance sí son procesos aparte.

**Alternativas.** *A2A entre servicios* desde el inicio: aislamiento real, a cambio de red, despliegue y trazas que todavía no aportan.

**Consecuencias.** Bien: demo y pruebas rápidas; separar un agente no cambia su contrato. Mal: **no hay aislamiento entre agentes**: un fallo de código en uno podría usar la clave de firma. La atenuación en 0.1 es un contrato verificado, no una frontera de seguridad entre agentes.
