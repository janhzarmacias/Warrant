# Warrant

Arquitectura de referencia para resolver reclamos de clientes con agentes que pueden mover dinero, con identidad delegada, permisos que solo disminuyen y auditoría de punta a punta. **Datos sintéticos, pagos simulados, no es para producción.** Versión 0.1 (núcleo).

## Demo en un comando

```bash
pip install -e ".[dev]" && python -m warrant.demo
```

No necesita Docker ni claves: usa sustitutos en memoria de Agent Gateway y Clearance.

Con servicios reales (API, MCP de pedidos, PostgreSQL y Agent Gateway):

```bash
docker compose -f deploy/compose/docker-compose.yml up --build --wait
```

Comprobado el 2026-12-12: `python scripts/compose_check.py` pasa 11 verificaciones (reinicio, aprobación, auditoría de solo anexar en PostgreSQL). Para añadir Clearance, ver [integración](docs/integration.md).

## Flujo

```mermaid
flowchart LR
  C[Cliente] -->|token| A[API]
  A --> S[Supervisor<br/>máquina de estados]
  S --> T[Triage]
  S --> O[Pedidos] -->|MCP| M[(Servidor de pedidos)]
  S --> P[Política] -->|MCP| K[Clearance]
  S --> R[Reembolso] -->|HTTP| G[Agent Gateway]
  S --> L[(Auditoría<br/>hashes encadenados)]
  G -->|aprobación| H[Operador]
```

Cada flecha del supervisor lleva un token nuevo y más estrecho: `cliente → supervisor → agente`.

| Monto (riesgo bajo) | Resultado |
|---|---|
| Hasta 25 USD | Automático |
| 25 a 100 USD | Aprobación humana |
| Más de 100 USD | Escalado a una persona |

## Pruebas

```bash
pytest --cov
```
```bash
PYTHONPATH="services:." python -m evals.runners.reference
```

En PowerShell: `$env:PYTHONPATH="services;."; python -m evals.runners.reference`. `python scripts/smoke.py` levanta API y MCP como procesos y resuelve un caso.

Última medición local (2026-12-12): 242 pruebas (14 contra el Gateway real y 6 contra Clearance real, que se omiten sin ellos), 94 % de cobertura, 60/60 casos de referencia, costo de modelo 0 USD (no hay modelo). Los casos de referencia los escribió quien escribió las reglas: comprueban regresiones, no capacidad de generalizar.

## Qué falta

- 0.2: Keycloak e intercambio de tokens, agente de Riesgo y de Comunicación, cola de aprobación, tiempos límite, OpenTelemetry, suites adversarial y de fiabilidad, modelo de amenazas. No hay todavía señal de riesgo ni marca de instrucciones sospechosas.
- 0.3: Azure, panel, presupuesto, revocación, manual de operación.

Más: [integración](docs/integration.md) · [requisitos](docs/requirements.md) · [decisiones](docs/adr/).
