# Referencia en Azure

> **Compila, pero no se ha desplegado.** `bicep build` y `bicep lint` (0.49.2) pasan sin errores ni advertencias. Ni la plantilla ni `deploy.ps1` se han ejecutado contra Azure.

Necesita una copia local de Agent Gateway en su rama `warrant-0.2` (`-GatewayDir`, por defecto `../Agent-Gateway/repo`).

```powershell
./deploy/azure/deploy.ps1 -ResourceGroup warrant-rg -ApiClientId <id de la app en Entra ID>
```

| Pieza | Servicio |
|---|---|
| API, cola, pedidos, Gateway, carga de datos | Azure Container Apps (una réplica cada uno) |
| Entrada | API Management (consumo), valida el JWT |
| Identidad de personas | Microsoft Entra ID |
| Secretos | Key Vault, montados como archivos con identidad administrada |
| Datos | PostgreSQL Flexible Server B1ms |
| Trazas | Agente OpenTelemetry de Container Apps → Application Insights (solo gRPC) |

## Antes de ejecutar

1. Registrar en Entra ID una aplicación para la API con los roles `customer`, `approver`, `operator` y `auditor` (salen en el claim `roles`).
2. Configurar el claim `customer_id` para los clientes (asignación de claims de la aplicación).

## Lo que esta referencia no cubre

- Red privada: PostgreSQL admite servicios de Azure y la cola tiene entrada pública protegida por token.
- El Gateway guarda su estado en SQLite dentro del contenedor: **se pierde al reiniciar** (aprobaciones pendientes incluidas).
- Las claves de Entra ID del Gateway son un archivo: si rotan, hay que volver a desplegar.
- Azure AI Foundry no se crea: ningún agente usa un modelo.
- Sin firma ni escaneo de imágenes.

## Costo estimado

Precios de lista de `eastus2`, consultados el 2026-12-12 en la API de precios de Azure; 730 h al mes, sin descontar la cuota gratuita de Container Apps.

| Concepto | USD/mes aprox. |
|---|---|
| 4 apps (0,25 vCPU y 0,5 GiB, casi siempre inactivas) | 24 |
| PostgreSQL B1ms (solo cómputo) | 12 |
| Container Registry Basic | 5 |
| API Management (consumo, bajo 1 M de llamadas), Key Vault | ≈ 0 |
| **Total sin almacenamiento de base ni ingesta de registros** | **≈ 41** |

El almacenamiento de PostgreSQL y el precio por GB de registros no se verificaron. Para no seguir pagando: `az group delete -n warrant-rg`.
