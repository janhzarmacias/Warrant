# Warrant

[![ci](https://github.com/janhzarmacias/Warrant/actions/workflows/ci.yml/badge.svg)](https://github.com/janhzarmacias/Warrant/actions/workflows/ci.yml)
[![licencia](https://img.shields.io/badge/licencia-MIT-blue)](LICENSE)

[Read in English](README.md)

**Agentes que resuelven reclamos y pueden mover dinero, sin perder el control.** Arquitectura de referencia empresarial con identidad delegada, permisos que solo disminuyen y auditoría de punta a punta.

Cuando las empresas despliegan agentes con una cuenta de servicio compartida, nadie puede responder quién autorizó una acción, con qué derechos y en nombre de quién. En Warrant la autoridad viaja con la solicitud y **solo puede reducirse en cada salto**: toda acción queda atada a una persona identificable.

## Qué ofrece

| Capacidad | Cómo |
|---|---|
| Identidad delegada | Tokens con la cadena completa (RFC 8693: `sub` y `act`), destinatario único y vigencia corta |
| Permisos que solo disminuyen | Alcance, monto, pedido y tiempo se recortan en cada salto; ampliarlos se rechaza y se audita |
| Dinero bajo reglas | Políticas deterministas y versionadas: el modelo propone, la política decide |
| Humano en el circuito | Cola de aprobación con identidad verificada; nadie aprueba su propio reembolso |
| Sin pagos duplicados | Idempotencia y recuperación tras caídas; ante la duda, decide una persona |
| Auditoría | Registro de solo anexar con hashes encadenados |
| Observabilidad | Una traza por caso, métricas, panel y alertas |
| Operación | Presupuesto por caso, revocación y manual de operación |

## Arquitectura

```mermaid
flowchart LR
  I[Proveedor de identidad] --> A
  C[Cliente] -->|token| A[API de casos]
  A --> S[Supervisor<br/>máquina de estados]
  S --> T[Triage]
  S --> O[Pedidos] -->|MCP| M[(Servidor de pedidos)]
  S --> P[Política] -->|MCP| K[Clearance]
  S --> Q[Riesgo]
  S --> R[Reembolso] -->|HTTP| G[Agent Gateway]
  S --> W[Comunicación]
  S --> L[(Auditoría)]
  G -->|aprobación| H[Cola de aprobación] --> U[Operador]
  I --> H
```

Cada flecha del supervisor lleva un token nuevo y más estrecho: `cliente → supervisor → agente`.

| Monto (riesgo bajo) | Resultado |
|---|---|
| Hasta 25 USD | Automático |
| 25 a 100 USD | Aprobación humana |
| Más de 100 USD | Escalado a una persona |

Con riesgo medio hace falta aprobación; con riesgo alto se deniega y se revisa. Las cifras son de ejemplo y se cambian en `policies/`, sin tocar código.

## Empezar

Requiere Python 3.11 o posterior y git.

```bash
git clone https://github.com/janhzarmacias/Warrant.git
cd Warrant
python -m venv .venv
```

Active el entorno (`.venv\Scripts\Activate.ps1` en PowerShell, `source .venv/bin/activate` en Linux o macOS):

```bash
pip install -e ".[dev]"
python -m warrant.demo
```

La demo no necesita Docker ni claves: usa sustitutos en memoria de Agent Gateway y Clearance.

## Plataforma completa con Docker

Keycloak, PostgreSQL, Agent Gateway, API, cola de aprobación, Jaeger, Prometheus y Grafana:

```bash
docker compose -f deploy/compose/docker-compose.yml up --build --wait
```

El primer arranque descarga las imágenes y puede tardar unos 10 minutos; después, unos 3. Verifíquela con datos recién cargados con `python scripts/compose_check.py` (20 comprobaciones) y apáguela borrando los datos de demo con `docker compose -f deploy/compose/docker-compose.yml down -v`.

| Servicio | URL | Acceso de demo |
|---|---|---|
| API de casos | http://localhost:9000/docs | `cliente1` |
| Cola de aprobación | http://localhost:9002 | `operador` |
| Panel (Grafana) | http://localhost:3000 | solo lectura |
| Alertas (Prometheus) | http://localhost:9090/alerts | — |
| Trazas (Jaeger) | http://localhost:16686 | — |
| Keycloak | http://localhost:8082 | realm `warrant` |

Los usuarios y contraseñas de demo están en `deploy/keycloak/realm-warrant.json`. Para usar además Clearance como base de conocimiento, ver [integración](docs/integration.md).

## Modelos

Los agentes funcionan sin modelo, con reglas. Con uno, Triage clasifica, Riesgo puede **subir** el riesgo y Comunicación redacta; cada salida se valida y, si falla, se usa la regla. Montos, aprobaciones y pagos nunca los decide un modelo, y un reembolso solo se paga sin persona si el modelo está seguro y las reglas no ven otra causa.

### Resultados

Clasificación de reclamos con `gpt-6-luna` en Microsoft Foundry, sobre 160 textos que no se usaron para escribir sus instrucciones:

| | Reglas | Modelo |
|---|---|---|
| Categoría correcta | 61 % | **91 %** |
| Enviados a reembolso sin serlo | 5 de 160 | 1 de 160 |
| Reclamos válidos resueltos sin persona | 63 de 120 | **106 de 120** |

Medición del 2026-12-13 con reclamos sintéticos; mediana de 1,5 s por reclamo.

### Conectar su propio modelo

**Foundry, iniciando sesión** (sin clave ni archivos):

```bash
pip install -e ".[foundry]"
python scripts/try_foundry.py
```

En Windows con el módulo `Az.Accounts`: `.\scripts\try_foundry.ps1`. Su cuenta necesita el rol "Cognitive Services User" o "Foundry User". No se guarda ni la dirección ni la credencial.

**Cualquier API compatible con OpenAI:** copie `.env.example` como `.env` (no se sube a git) y complételo. Con Docker, añada `--env-file .env`.

**Sin clave, en local:** `pip install -e ".[local]"` y `WARRANT_TRIAGE=similitud` en `.env`. Compara cada reclamo con los ejemplos de `policies/triage_examples.yaml` usando `multilingual-e5-small` (descarga de unos 450 MB; el texto no sale del equipo). Acierta un 84 % sobre 80 textos nuevos, frente a 57 % de las reglas.

## Calidad

Cada cambio pasa en CI las pruebas, el contrato con Agent Gateway, la plataforma completa en Docker, la plantilla de Azure y el escaneo de secretos.

| Suite | Resultado | Umbral |
|---|---|---|
| Referencia | 60 de 60 | 90 % |
| Adversarial: inyección, escalada de privilegios, fugas | 80 de 80 | 0 violaciones |
| Fiabilidad: caídas, reintentos, reinicios | 20 de 20 | 0 duplicados |
| Latencia p95, caso automático | 2 s | 20 s |
| Latencia p95, paso de reembolso | 107 ms | 400 ms |

Las latencias son de una prueba ligera en una máquina, sin modelo ([mediciones](docs/measurements.md)).

```bash
pytest --cov
PYTHONPATH="services:." python -m evals.runners.adversarial
```

En PowerShell, primero `$env:PYTHONPATH="services;."`. Las otras suites son `evals.runners.reference` y `evals.runners.reliability`.

## Despliegue en Azure

La referencia en [`deploy/azure`](deploy/azure/README.md) describe Container Apps, API Management, Key Vault, Entra ID, PostgreSQL y Application Insights en Bicep, con su costo estimado. La plantilla se compila en CI.

## Alcance

Warrant usa datos sintéticos y pagos simulados: está pensado para diseñar, probar y gobernar cadenas de agentes. Antes de llevarlo a una organización, revise las condiciones del [modelo de amenazas](docs/threat-model.md) y de la [referencia de Azure](deploy/azure/README.md).

## Documentación

[Manual de operación](docs/runbook.md) · [Modelo de amenazas](docs/threat-model.md) · [Integración](docs/integration.md) · [Requisitos y trazabilidad](docs/requirements.md) · [Decisiones de arquitectura](docs/adr/)

## Proyectos relacionados

[Clearance](https://github.com/janhzarmacias/Clearance-RAG), conocimiento con permisos aplicados en la base de datos, y [Agent Gateway](https://github.com/janhzarmacias/Agent-Gateway), ejecución controlada de acciones.

Licencia [MIT](LICENSE).
