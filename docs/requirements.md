# Requisitos y trazabilidad (hito 0.1)

| Requisito | Prueba | ADR | Estado |
|---|---|---|---|
| RF-01 Reclamo autenticado por API | `tests/test_api.py` | 004 | Cumplido con emisor local; Keycloak en 0.2 |
| RF-02 Máquina de estados | `tests/test_state_and_audit.py` | 001, 007 | Cumplido |
| RF-03 Persistencia y recuperación | `tests/test_flow.py` (caídas) | 007, 008 | Cumplido (SQLite en pruebas, PostgreSQL con `scripts/compose_check.py`) |
| RF-04 Triage | `tests/test_triage.py` | 003 | Cumplido (reglas) |
| RF-05 Política vía Clearance según rol | `tests/test_integrations.py` | 006 | Cumplido; contrato en `tests/test_contract_clearance.py` |
| RF-06 Pedidos por MCP, limitado al cliente | `tests/test_mcp_orders.py` | 002, 004 | Cumplido |
| RF-07 Reembolso solo por Agent Gateway | `tests/test_integrations.py`, `tests/test_flow.py` | 008 | Cumplido; contrato contra el Gateway real en `tests/test_contract_gateway.py` |
| RF-08 Auditoría con cadena de delegación | `tests/test_state_and_audit.py`, `tests/test_identity.py` | 004 | Cumplido |
| RF-09 Umbrales de monto | `tests/test_policy.py`, `tests/test_config.py` | 006 | Cumplido |

RF-10 a RF-18 pertenecen a 0.2 y 0.3. De RF-10 ya existe la atenuación en el emisor local (`tests/test_identity.py`).

Los requisitos no funcionales (RNF) se miden a partir de 0.2, salvo la cobertura (RNF-13), que la CI exige en 85 % o más.
