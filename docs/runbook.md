# Manual de operación

Demo local. `$F` = `-f deploy/compose/docker-compose.yml`. Panel: http://localhost:3000 · alertas: http://localhost:9090/alerts · trazas: http://localhost:16686 · cola: http://localhost:9002

Token de operador (PowerShell; la contraseña de demo está en `deploy/keycloak/realm-warrant.json`):

```powershell
$p = @{grant_type="password"; client_id="warrant-cli"; username="operador"; password=(Read-Host "Contraseña")}
$t = (Invoke-RestMethod http://localhost:8082/realms/warrant/protocol/openid-connect/token -Method Post -Body $p).access_token
```

## Revisar un caso

1. En la cola aparecen pendientes, borradores y escalados con decisión, riesgo y motivos.
2. Historial completo: `GET /cases/<id>/audit` con el token del cliente, o en PostgreSQL:
   `docker compose $F exec db psql -U warrant -c "select seq,action,result,chain,detail from audit_events where case_id='<id>' order by seq"`
3. Traza: en Jaeger, servicio `warrant-api`, etiqueta `warrant.case_id=<id>`.

## Pico de denegaciones (`PicoDeDenegaciones`)

1. Ver motivos: `select detail from audit_events where action='decision' and result='denegado' order by seq desc limit 50`.
2. Si cambió `policies/refunds.yaml` o `risk.yaml`, revertir y reiniciar `api`.
3. Si es un abuso concentrado, los motivos de riesgo lo muestran; revocar los casos abiertos.
4. Si no se entiende la causa, suspender el agente de reembolso (abajo): los casos pasan a personas.

## Revocar un caso

`POST /queue/<id>/revoke` con rol `operator` y `{"reason": "..."}`. Cancela la aprobación pendiente y detiene los pasos siguientes. No revoca un pago ya emitido (responde 409). Si la auditoría muestra `pago_en_curso` o `revocacion.tardia`, comprobar en el Gateway si el pago salió y corregirlo fuera del sistema.

## Parar todos los pagos

```powershell
Invoke-RestMethod http://localhost:8080/v1/agents/warrant-refund/suspend -Method Post -Headers @{Authorization="Bearer $t"} -ContentType "application/json" -Body "{}"
```

Reanudar: el mismo comando con `resume`. Mientras está suspendido los casos se escalan, no se deniegan.

## Cortar el acceso de una persona

En Keycloak, deshabilitar el usuario (su token vale hasta 5 minutos más). En Clearance, `rag-acl revoke <usuario>`.

## Casos que superan el presupuesto

`presupuesto_excedido` en la auditoría. Revisar reintentos en el panel: casi siempre es una herramienta fallando. El límite está en `policies/budget.yaml`.

## Resultado desconocido de un pago

Motivo `resultado_desconocido`: **no reintentar**. Buscar `operation_key` `refund:<pedido>` en el registro del Gateway. El pedido queda bloqueado en la tabla `operations` hasta que una persona cambie su estado a `ejecutado` o `denegado`.

## Reiniciar sin perder estado

`docker compose $F restart api approvals mcp-orders gateway`. El estado vive en volúmenes. `down -v` **borra** casos, auditoría y claves. Un caso que quedó a medias se retoma con `POST /cases/<id>/resume`.

## Auditoría que no verifica (`AuditoriaAlterada`)

Parar la escritura, copiar la base y el registro del Gateway, y comparar con un ancla anterior (`GET /v1/audit/head`). `verify()` indica el primer evento defectuoso. No "reparar" la cadena.
