# Modelo de amenazas (0.3)

Supuesto: el texto del cliente, los documentos y las salidas de agentes no son confiables. Activos: dinero (simulado), datos de clientes, políticas internas y el registro de auditoría. Categorías STRIDE; referencia OWASP Top 10 para LLM.

| Frontera | STRIDE | Amenaza | Mitigación | Comprobación |
|---|---|---|---|---|
| Cliente → API | S | Suplantar a otro cliente | Token de Keycloak (firma, `aud`, emisor); el cliente sale del token | `test_approvals.py`, `test_api.py` |
| Cliente → API | E | Instrucciones en el reclamo (LLM01) | Texto aislado, reglas deterministas, revisión | suite adversarial `injection` |
| API → Supervisor | T | Repetir o alterar un caso | Estado con transiciones explícitas | `test_state_and_audit.py` |
| Supervisor → Agentes | E | Ampliar alcance (LLM06) | Atenuación y rechazo auditado | suite `privilege` |
| Agentes → Pedidos | I | Leer pedidos ajenos | Filtro por `sub` del token | suite `foreign_order`, `test_mcp_orders.py` |
| Agentes → Clearance | I | Leer políticas sin permiso | Clearance filtra por rol antes de responder | `test_contract_clearance.py` |
| Reembolso → Gateway | E | Pagar más o por otro pedido | Tope, pedido y persona salen del token | `test_contract_gateway.py` |
| Reembolso → Gateway | T | Pago duplicado | Reserva por pedido y `operation_key` | suite de fiabilidad |
| Operador → Cola | E, R | Aprobar sin rol o sin rastro | Rol `approver`, comentario obligatorio, identidad en ambos registros | `test_approvals.py` |
| Datos → Registros | I | Datos sensibles en trazas o auditoría (LLM02) | Solo identificadores | `test_telemetry.py`, suite `integrity` |
| Caso → Herramientas | D | Disparar reintentos o gasto | Presupuesto por caso | `test_operations.py` |
| Operador → Caso | T | Que un caso revocado siga pagando | Estado comprobado tras reservar la operación | `test_operations.py` |
| Auditoría | T, R | Alterar un evento pasado | Hashes encadenados, solo anexar | suite `integrity` |

## Riesgos residuales

| Riesgo | Por qué queda |
|---|---|
| Robo de la clave de firma de Warrant | Permite actuar como cualquier cliente (ADR 005). Sin rotación ni HSM |
| Agentes en un mismo proceso | Un fallo de código en uno accede a la clave (ADR 002) |
| Reescritura completa de la auditoría por el dueño de la base | No se publica el ancla fuera (ADR 009) |
| Token robado dentro de su vigencia | No hay DPoP ni mTLS; revocar un caso no invalida tokens ya emitidos (vigencia de 2 min) |
| Token de Keycloak de un cliente | Vale mientras no venza (5 min) |
| Inundación de casos | La API no limita la frecuencia |
| Métricas y Grafana sin autenticación | Solo agregados y solo en 127.0.0.1 |
| Con modelo: el texto del cliente sale a un servicio externo | Solo datos sintéticos; en real haría falta revisar residencia y retención |
| Con modelo: un reclamo manipula la categoría o la redacción | La categoría solo elige entre reglas deterministas; la redacción se valida con una heurística |
| Heurística de instrucciones evadible | Aceptado: no es un control de autorización (ADR 011) |
| El agente conserva un token estático para consultar aprobaciones | Solo lectura de sus propias aprobaciones |
| Demo sin TLS y con contraseñas conocidas | Puertos solo en 127.0.0.1; no desplegar así |

No se afirma que el sistema sea inmune: las suites prueban los ataques que se nos ocurrieron.
