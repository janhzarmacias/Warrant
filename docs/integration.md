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

## Cambios de 0.2 en los otros repositorios

Están en ramas locales `warrant-0.2`, **sin publicar**.

| Repositorio | Commit | Cambio |
|---|---|---|
| Agent Gateway | `4ad0995` | Tokens delegados (persona, actor, alcance, tope y pedido), idempotencia por `operation_key`, `traceparent` anotado en auditoría (ADR 0015 allí) |
| Clearance | `a8e091a` | El servidor MCP acepta tokens delegados de un segundo emisor |

Pendiente: publicar ambas ramas, guardar el identificador de traza en la auditoría de Clearance y que el Gateway emita sus propios tramos.

## Agent Gateway

`POST /v1/tool-calls` con el token delegado y `X-Agent-Id: warrant-refund`; la política es `policies/gateway.yaml`. Contrato: `tests/test_contract_gateway.py`.

```powershell
$env:AGENT_GATEWAY_PYTHON="<entorno con agent-gateway>/Scripts/python.exe"; python -m pytest tests/test_contract_gateway.py
```

Solo un rechazo por regla de argumentos deniega el reclamo; cualquier otro, y las aprobaciones vencidas o revocadas, pasan el caso a una persona.

## Clearance

No forma parte del compose de Warrant. Con Warrant ya levantado, en la carpeta de Clearance (rama `warrant-0.2`):

```powershell
$env:WARRANT_DIR="<carpeta de Warrant>"
docker compose -f docker-compose.yml -f "$env:WARRANT_DIR/deploy/compose/clearance-override.yml" up -d --build --wait
```

Y en la de Warrant:

```powershell
$env:CLEARANCE_MCP_URL="http://host.docker.internal:8001/mcp"; docker compose -f deploy/compose/docker-compose.yml up -d --wait
```

El agente de Política presenta su token delegado: Clearance registra al cliente como persona y `soporte` como rol. Ya no hace falta un token de servicio. El corpus de Clearance no trae reglas sobre producto dañado ni entrega tardía; el override añade la política de Warrant.

## Limitaciones

- La identidad delegada la emite Warrant, no Keycloak (ADR 005), y el compose usa un Keycloak propio en el puerto 8082, no el de Clearance.
- El agente consulta aprobaciones con un token estático.
- Sin Clearance se usa un sustituto local que filtra en Python: no prueba nada sobre fugas.
- Sin Docker, `SimulatedGateway` replica las reglas pero no presupuesto, frecuencia ni auditoría.
