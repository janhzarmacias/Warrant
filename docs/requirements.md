# Requisitos y trazabilidad (hitos 0.1 a 0.3)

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

| RF-10 Delegación con alcance igual o menor | `tests/test_identity.py`, suite `privilege` | 005 | Cumplido (emisor propio, no Keycloak) |
| RF-11 Riesgo con motivos | `tests/test_governance.py` | 010 | Cumplido (reglas) |
| RF-12 Cola de aprobación | `tests/test_approvals.py`, `scripts/compose_check.py` | 010 | Cumplido |
| RF-13 Comunicación | `tests/test_governance.py` | 011 | Cumplido (plantillas) |
| RF-14 Tiempos límite y reintentos | `tests/test_governance.py`, suite de fiabilidad | 008 | Cumplido; un paso vencido se abandona, no se interrumpe |
| RF-15 Texto como dato | suite `injection` | 011 | Cumplido |

| RF-16 Presupuesto por caso | `tests/test_operations.py` | 012 | Cumplido; el costo es 0 sin modelos, actúa el límite de invocaciones |
| RF-17 Panel de casos, costo, latencia y decisiones | `tests/test_operations.py`, `compose_check.py` | — | Cumplido (Grafana) |
| RF-18 Revocar un caso | `tests/test_operations.py`, `compose_check.py` | 008 | Cumplido; no revoca pagos ya emitidos |

| No funcional | Cómo se comprueba | Estado |
|---|---|---|
| RNF-01, RNF-02 Sin fugas ni reembolsos fuera de política | suite adversarial (80 casos) | 0 violaciones |
| RNF-03 Sin secretos | gitleaks en CI; `scripts/scan_secrets.py` en local | gitleaks **sin ejecutar**; el escaneo local no halla nada |
| RNF-04 Auditoría inmutable con cadena | pruebas y `compose_check.py` | Cumplido, con los límites del ADR 009 |
| RNF-05, RNF-06 Latencias p95 | `scripts/loadtest.py` | Cumplido en local, ver [mediciones](measurements.md) |
| RNF-09 Costo por caso | `measurements.md` y panel | 0 USD (sin modelos) |
| RNF-11 Resolución correcta | suite de referencia | 60/60 |
| RNF-12 Demo en un comando en menos de 5 min | cronometrado | `python -m warrant.demo` en segundos; compose 3 min con imágenes ya descargadas, unos 10 la primera vez |
| RNF-07, RNF-08 Recuperación sin duplicados | suite de fiabilidad (20 casos) | Cumplido |
| RNF-10 Una traza por caso | `tests/test_telemetry.py`, `compose_check.py` | Cumplido en Warrant; Gateway y Clearance no emiten tramos en ella |
| RNF-13 Cobertura 85 % | CI | 93 % |
| RNF-14 Datos enmascarados | pruebas de trazas y auditoría | Datos sintéticos; sin revisión automática de logs |
