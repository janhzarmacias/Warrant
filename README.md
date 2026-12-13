# Warrant

Arquitectura de referencia para resolver reclamos de clientes con agentes que pueden mover dinero, con identidad delegada, permisos que solo disminuyen y auditoría de punta a punta. **Datos sintéticos, pagos simulados, no es para producción.** Versión 0.3 (empresa).

## Empezar

Requiere Python 3.11 o posterior y git. Docker solo para la demo completa.

```bash
git clone https://github.com/janhzarmacias/Warrant.git
cd Warrant
python -m venv .venv
```

Active el entorno (`.venv\Scripts\Activate.ps1` en PowerShell, `source .venv/bin/activate` en Linux o macOS) y ejecute:

```bash
pip install -e ".[dev]"
python -m warrant.demo
```

No necesita Docker ni claves: usa sustitutos en memoria de Agent Gateway y Clearance.

## Demo completa con Docker

Keycloak, PostgreSQL, Agent Gateway, Jaeger, Prometheus, Grafana, API y cola de aprobación:

```bash
docker compose -f deploy/compose/docker-compose.yml up --build --wait
```

Descarga Agent Gateway desde GitHub, fijado a un commit. El primer arranque baja las imágenes y puede tardar unos 10 minutos; después, unos 3. Para comprobarla, con datos recién cargados: `python scripts/compose_check.py`. Para apagarla y borrar los datos de demo: `docker compose -f deploy/compose/docker-compose.yml down -v`.

| Servicio | URL | Usuario de demo |
|---|---|---|
| API de casos | http://localhost:9000/docs | `cliente1` |
| Cola de aprobación | http://localhost:9002 | `operador` |
| Panel (Grafana) | http://localhost:3000 | solo lectura |
| Alertas (Prometheus) | http://localhost:9090/alerts | — |
| Trazas (Jaeger) | http://localhost:16686 | — |
| Keycloak | http://localhost:8082 | realm `warrant` |

Los usuarios de demo y sus contraseñas están en `deploy/keycloak/realm-warrant.json`.

## Con un modelo (Foundry u otro compatible con OpenAI)

```powershell
Copy-Item .env.example .env
```

Complete `.env` (no se sube a git) y ejecute:

```powershell
python -m evals.runners.triage
```

```powershell
python scripts\try_model.py "La pantalla no enciende desde que abrí la caja."
```

| Agente | Qué hace el modelo | Si falla |
|---|---|---|
| Triage | Elige una categoría de la lista | Reglas |
| Riesgo | Puede **subir** el riesgo si ve manipulación | Reglas |
| Comunicación | Redacta; se rechaza si inventa montos, plazos o estados | Plantilla |

Montos, aprobaciones y pagos siguen siendo deterministas. Con Docker: añadir `--env-file .env` al `docker compose ... up`.

### Probar con Foundry iniciando sesión (sin clave ni `.env`)

```bash
pip install -e ".[foundry]"
python scripts/try_foundry.py
```

En Windows con el módulo `Az.Accounts` de PowerShell se puede usar `.\scripts\try_foundry.ps1`, que inicia sesión con ese módulo y no escribe archivos. El script pide la dirección del recurso y el nombre de la implementación, abre el navegador para iniciar sesión con Microsoft Entra ID y no guarda nada. Si su organización rechaza el inicio de sesión, se puede teclear la clave del recurso, que no se muestra ni se guarda. Con inicio de sesión, su cuenta necesita el rol "Cognitive Services User" o "Foundry User" en el recurso.

### Resultado con un modelo real

Medido el 2026-12-13 con `gpt-6-luna` en Microsoft Foundry sobre 160 reclamos (dos conjuntos de 80 en `evals/datasets/`, ninguno usado para escribir las instrucciones del modelo):

| | Reglas | `gpt-6-luna` |
|---|---|---|
| Categoría correcta | 98 de 160 (61 %) | **145 de 160 (91 %)** |
| Enviados a reembolso sin serlo | 5 | 1 |
| Reclamos válidos que se pagarían sin persona (de 120) | 63 | 106 |
| De ellos, mal clasificados | 5 | 1 |

De los 15 fallos del modelo, 14 fueron hacia "otro" (decide una persona). Mediana de 1,5 s por reclamo. Son reclamos inventados por otra IA, no de clientes, y no se calculó el costo en dinero.

## Sin clave: clasificación por similitud

```powershell
python -m pip install -e ".[local]"
```

Ponga `WARRANT_TRIAGE=similitud` en `.env`. La primera vez descarga `multilingual-e5-small` (unos 450 MB); después corre en la CPU y el texto no sale del equipo. Los ejemplos están en `policies/triage_examples.yaml`.

| Sobre 80 reclamos que no se usaron para construirlo | Solo reglas | Similitud |
|---|---|---|
| Categoría correcta | 46 (57 %) | **67 (84 %)** |

Los generó otro modelo (Haiku), no son de clientes reales. Unos 160 ms por reclamo.

**Control:** si las reglas y los ejemplos no coinciden con claridad, el reembolso no se paga solo: lo aprueba una persona. Con eso, ningún reclamo mal clasificado se pagaría solo en dos conjuntos de 80; el control se añadió tras ver esos errores, así que esa cifra no es independiente. El precio: solo **24 de 60** reclamos válidos quedan en condiciones de pagarse sin persona.

Sin esta opción ni un modelo, deciden las reglas (57 % y 65 % en dos conjuntos nuevos). No ajuste ejemplos ni reglas mirando `evals/datasets/triage_*.jsonl`: dejan de servir como medida.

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

Última medición local (2026-12-13): 335 pruebas sin servicios externos, referencia 60/60, adversarial 80/80 sin violaciones, fiabilidad 20/20. Latencia p95 de la ruta automática 2 s y del paso de reembolso 107 ms ([mediciones](docs/measurements.md)). **Sin un modelo configurado el costo por caso es 0 USD.** Las suites miden los controles, no la comprensión, y sus casos los escribió quien escribió las reglas.

## Qué falta

- Medir el modelo en Riesgo y Comunicación con un conjunto propio, y calcular el costo por caso (ADR 012).
- Desplegar la [referencia de Azure](deploy/azure/README.md): la plantilla compila pero **no se ha desplegado**.
- Alta disponibilidad, rotación de claves, TLS y escaneo y firma de imágenes: nada de esto está, y por eso no es para producción.

Más: [manual de operación](docs/runbook.md) · [amenazas](docs/threat-model.md) · [integración](docs/integration.md) · [requisitos](docs/requirements.md) · [decisiones](docs/adr/).

## Proyectos relacionados y licencia

[Clearance](https://github.com/janhzarmacias/Clearance-RAG) (conocimiento con permisos) y [Agent Gateway](https://github.com/janhzarmacias/Agent-Gateway) (acciones controladas). Licencia [MIT](LICENSE).
