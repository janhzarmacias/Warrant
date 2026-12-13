# Warrant

Arquitectura de referencia para resolver reclamos de clientes con agentes que pueden mover dinero, con identidad delegada, permisos que solo disminuyen y auditoría de punta a punta. **Datos sintéticos, pagos simulados, no es para producción.** Versión 0.2 (gobierno).

## Demo en un comando

```bash
pip install -e ".[dev]" && python -m warrant.demo
```

No necesita Docker ni claves: usa sustitutos en memoria de Agent Gateway y Clearance.

Con servicios reales (Keycloak, PostgreSQL, Agent Gateway, Jaeger, API y cola de aprobación):

```bash
docker compose -f deploy/compose/docker-compose.yml up --build --wait
```

Necesita Agent Gateway en su rama `warrant-0.2` (por defecto en `../Agent-Gateway/repo`, o `GATEWAY_DIR`). Comprobado el 2026-12-12: `python scripts/compose_check.py` pasa 15 verificaciones, con datos recién cargados.

| Servicio | URL | Usuario de demo |
|---|---|---|
| API de casos | http://localhost:9000/docs | `cliente1` |
| Cola de aprobación | http://localhost:9002 | `operador` |
| Trazas (Jaeger) | http://localhost:16686 | — |
| Keycloak | http://localhost:8082 | realm `warrant` |

Los usuarios de demo y sus contraseñas están en `deploy/keycloak/realm-warrant.json`.

## Flujo

```mermaid
flowchart LR
  C[Cliente] -->|token| A[API]
  A --> S[Supervisor<br/>máquina de estados]
  S --> T[Triage]
  S --> O[Pedidos] -->|MCP| M[(Servidor de pedidos)]
  S --> P[Política] -->|MCP| K[Clearance]
  S --> Q[Riesgo]
  S --> W[Comunicación]
  S --> R[Reembolso] -->|HTTP| G[Agent Gateway]
  S --> L[(Auditoría<br/>hashes encadenados)]
  G -->|aprobación| H[Cola de aprobación] --> U[Operador]
  I[Keycloak] --> A
  I --> H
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

```bash
PYTHONPATH="services:." python -m evals.runners.adversarial
```
```bash
PYTHONPATH="services:." python -m evals.runners.reliability
```

Última medición local (2026-12-12): 277 pruebas (más 6 contra Clearance, que se omiten sin él), 93 % de cobertura, referencia 60/60, adversarial 80/80 sin violaciones, fiabilidad 20/20. No hay modelo, así que el costo es 0 y las suites miden los controles, no la comprensión; los casos los escribió quien escribió las reglas.

## Qué falta

- Publicar las ramas de Agent Gateway y Clearance y ejecutar la CI.
- Medir latencias con carga (RNF-05, RNF-06).
- 0.3: Azure, panel, presupuesto por caso, revocación, manual de operación.

Más: [amenazas](docs/threat-model.md) · [integración](docs/integration.md) · [requisitos](docs/requirements.md) · [decisiones](docs/adr/).
