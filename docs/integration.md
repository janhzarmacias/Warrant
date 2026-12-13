# Integración con Clearance y Agent Gateway

Verificado el 2026-12-12 leyendo `docs/mcp.md` y `mcp_server.py` de Clearance (commit `0ee813c`) y el código de Agent Gateway (`main`, versión 0.2.0).

## Hallazgos que difieren de la especificación

| Tema | Especificación | Realidad | Qué hace Warrant 0.1 |
|---|---|---|---|
| Herramienta de reembolso | `emitir_reembolso` | Solo existe `payments.refund` (lista fija en `tools.py`) | Usa `payments.refund` |
| Riesgo de la herramienta | — | `high` exige aprobación siempre | La declara `medium` |
| Idempotencia | "confirmar o añadir" | No existe | La garantiza Warrant (ADR 008) |
| Etiquetas | "v0.2 como base" | No hay etiquetas ni releases | Fija el commit `c4dd74d` (`GATEWAY_REF`) |
| Backend del reembolso | simulado | Función de demostración en el mismo proceso | Suficiente |
| Token de administración | — | `AGENT_GATEWAY_ADMIN_TOKEN` cumple cualquier rol, también aprobador | Solo demo |
| Resultado de aprobaciones | "por confirmar" | `GET /v1/approvals/{id}` | Consulta al reanudar el caso |
| Herramientas MCP de Clearance | "por confirmar" | `ask`, `search_documents`, `list_my_documents` | Usa `ask`; `abstained` o sin citas escala |

## Agent Gateway

Contrato verificado el 2026-12-12 contra el commit `c4dd74d` (`tests/test_contract_gateway.py`):

```powershell
$env:AGENT_GATEWAY_PYTHON="<entorno con agent-gateway>\Scripts\python.exe"; python -m pytest tests/test_contract_gateway.py
```

Solo un rechazo por regla de argumentos deniega el reclamo. Suspensión, presupuesto, credenciales, y aprobaciones vencidas o revocadas pasan el caso a una persona.

`POST /v1/tool-calls` con `Authorization: Bearer <token>` y `X-Agent-Id: warrant-refund`. La política es `policies/gateway.yaml`. Para aprobar en la demo:

```bash
curl -X POST http://localhost:8080/v1/approvals/<id>/decision \
  -H "Authorization: Bearer admin-solo-demo" -H "Content-Type: application/json" \
  -d '{"approve": true, "approver": "operador-demo"}'
```

y después `POST /cases/<caso>/resume` en Warrant.

## Clearance

Contrato verificado el 2026-12-12 (commit `0ee813c`, `tests/test_contract_clearance.py`) y flujo completo con los tres proyectos.

El corpus de Clearance no trae reglas sobre producto dañado ni entrega tardía: sin la política de Warrant responde "no sé" y esos casos se escalan. `deploy/compose/clearance-override.yml` la añade sin modificar su repositorio.

```powershell
$env:WARRANT_DIR="<carpeta de Warrant>"
docker compose -f docker-compose.yml -f "$env:WARRANT_DIR/deploy/compose/clearance-override.yml" up -d --wait
$env:CLEARANCE_TOKEN = docker compose exec -T api rag-acl mcp-token elena
```

Esos tres comandos se ejecutan en la carpeta de Clearance. En la de Warrant, con el mismo terminal:

```powershell
$env:CLEARANCE_MCP_URL="http://host.docker.internal:8001/mcp"; docker compose -f deploy/compose/docker-compose.yml up -d --build --wait
```

El token vence en una hora; después los casos se escalan hasta renovarlo. Para retirar la política: `docker compose up -d --wait` en Clearance.

## Limitaciones de 0.1

- Ni Clearance ni el Gateway validan los tokens delegados de Warrant; `on_behalf_of` lo declara Warrant y el Gateway se autentica con token estático.
- Sin Clearance se usa un sustituto local (`policies/knowledge/`) que filtra por rol en Python: sirve para la demo, no prueba nada sobre fugas.
- Sin Docker, el Gateway se sustituye por `SimulatedGateway`, que replica las reglas pero no presupuesto, frecuencia ni auditoría.
- La verificación de la cadena de auditoría del Gateway (`/v1/audit/verify`) queda para 0.2.
