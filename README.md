# Warrant

[![ci](https://github.com/janhzarmacias/Warrant/actions/workflows/ci.yml/badge.svg)](https://github.com/janhzarmacias/Warrant/actions/workflows/ci.yml)
[![license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[Leer en español](README.es.md)

**Agents that resolve customer claims and can move money, without losing control.** An enterprise reference architecture with delegated identity, permissions that only shrink, and end-to-end audit.

When companies deploy agents behind a shared service account, nobody can answer who authorized an action, with what rights, or on whose behalf. In Warrant the authority travels with the request and **can only be reduced at each hop**: every action is tied to an identifiable person.

## What it offers

| Capability | How |
|---|---|
| Delegated identity | Tokens carrying the full chain (RFC 8693: `sub` and `act`), a single audience and a short lifetime |
| Permissions that only shrink | Scope, amount, order and time are narrowed at every hop; attempts to widen them are rejected and audited |
| Money under rules | Deterministic, versioned policies: the model proposes, the policy decides |
| Human in the loop | Approval queue with verified identity; nobody approves their own refund |
| No duplicate payments | Idempotency and crash recovery; when in doubt, a person decides |
| Audit | Append-only log with chained hashes |
| Observability | One trace per case, metrics, dashboard and alerts |
| Operations | Per-case budget, revocation and an operations runbook |

## Architecture

```mermaid
flowchart LR
  I[Identity provider] --> A
  C[Customer] -->|token| A[Case API]
  A --> S[Supervisor<br/>state machine]
  S --> T[Triage]
  S --> O[Orders] -->|MCP| M[(Orders server)]
  S --> P[Policy] -->|MCP| K[Clearance]
  S --> Q[Risk]
  S --> R[Refund] -->|HTTP| G[Agent Gateway]
  S --> W[Communication]
  S --> L[(Audit)]
  G -->|approval| H[Approval queue] --> U[Operator]
  I --> H
```

Every arrow out of the supervisor carries a new, narrower token: `customer → supervisor → agent`.

| Amount (low risk) | Outcome |
|---|---|
| Up to 25 USD | Automatic |
| 25 to 100 USD | Human approval |
| Over 100 USD | Escalated to a person |

Medium risk requires approval; high risk is denied and reviewed. The figures are examples and are changed in `policies/`, without touching code.

## Getting started

Requires Python 3.11 or later and git.

```bash
git clone https://github.com/janhzarmacias/Warrant.git
cd Warrant
python -m venv .venv
```

Activate the environment (`.venv\Scripts\Activate.ps1` in PowerShell, `source .venv/bin/activate` on Linux or macOS):

```bash
pip install -e ".[dev]"
python -m warrant.demo
```

The demo needs neither Docker nor keys: it uses in-memory stand-ins for Agent Gateway and Clearance.

## Full platform with Docker

Keycloak, PostgreSQL, Agent Gateway, API, approval queue, Jaeger, Prometheus and Grafana:

```bash
docker compose -f deploy/compose/docker-compose.yml up --build --wait
```

The first start downloads the images and can take about 10 minutes; afterwards, about 3. Verify it on fresh data with `python scripts/compose_check.py` (20 checks) and shut it down, deleting the demo data, with `docker compose -f deploy/compose/docker-compose.yml down -v`.

| Service | URL | Demo access |
|---|---|---|
| Case API | http://localhost:9000/docs | `cliente1` |
| Approval queue | http://localhost:9002 | `operador` |
| Dashboard (Grafana) | http://localhost:3000 | read-only |
| Alerts (Prometheus) | http://localhost:9090/alerts | none |
| Traces (Jaeger) | http://localhost:16686 | none |
| Keycloak | http://localhost:8082 | realm `warrant` |

Demo users and passwords are in `deploy/keycloak/realm-warrant.json`. To also use Clearance as the knowledge base, see the [integration guide](docs/integration.md).

## Models

The agents work without a model, using rules. With one, Triage classifies, Risk can **raise** the risk level, and Communication drafts the reply; every output is validated and, if validation fails, the rule is used instead. Amounts, approvals and payments are never decided by a model, and a refund is only paid without a person if the model is confident and the rules see no other cause.

### Results

Claim classification with `gpt-6-luna` on Microsoft Foundry, over 160 texts that were not used to write its instructions:

| | Rules | Model |
|---|---|---|
| Correct category | 61 % | **91 %** |
| Sent to refund when they should not have been | 5 of 160 | 1 of 160 |
| Valid claims resolved without a person | 63 of 120 | **106 of 120** |

Measured on 2026-12-13 with synthetic claims; median of 1.5 s per claim.

### Connect your own model

**Foundry, signing in** (no key, no files):

```bash
pip install -e ".[foundry]"
python scripts/try_foundry.py
```

On Windows with the `Az.Accounts` module: `.\scripts\try_foundry.ps1`. Your account needs the "Cognitive Services User" or "Foundry User" role. Neither the address nor the credential is stored.

**Any OpenAI-compatible API:** copy `.env.example` to `.env` (it is not committed to git) and fill it in. With Docker, add `--env-file .env`.

**No key, locally:** `pip install -e ".[local]"` and `WARRANT_TRIAGE=similitud` in `.env`. It compares each claim with the examples in `policies/triage_examples.yaml` using `multilingual-e5-small` (a download of about 450 MB; the text never leaves the machine). It reaches 84 % on 80 new texts, compared with 57 % for the rules.

## Quality

Every change runs in CI: the tests, the Agent Gateway contract, the full platform in Docker, the Azure template and a secrets scan.

| Suite | Result | Threshold |
|---|---|---|
| Reference | 60 of 60 | 90 % |
| Adversarial: injection, privilege escalation, leaks | 80 of 80 | 0 violations |
| Reliability: crashes, retries, restarts | 20 of 20 | 0 duplicates |
| p95 latency, automatic case | 2 s | 20 s |
| p95 latency, refund step | 107 ms | 400 ms |

Latencies come from a light load test on a single machine, without a model ([measurements](docs/measurements.md)).

```bash
pytest --cov
PYTHONPATH="services:." python -m evals.runners.adversarial
```

In PowerShell, first run `$env:PYTHONPATH="services;."`. The other suites are `evals.runners.reference` and `evals.runners.reliability`.

## Azure deployment

The reference in [`deploy/azure`](deploy/azure/README.md) describes Container Apps, API Management, Key Vault, Entra ID, PostgreSQL and Application Insights in Bicep, with an estimated cost. The template compiles in CI.

## Scope

Warrant uses synthetic data and simulated payments: it is meant for designing, testing and governing agent chains. Before taking it to an organization, review the conditions in the [threat model](docs/threat-model.md) and the [Azure reference](deploy/azure/README.md).

## Documentation

The documentation is in Spanish.

[Operations runbook](docs/runbook.md) · [Threat model](docs/threat-model.md) · [Integration](docs/integration.md) · [Requirements and traceability](docs/requirements.md) · [Architecture decisions](docs/adr/)

## Related projects

[Clearance](https://github.com/janhzarmacias/Clearance-RAG), knowledge with permissions enforced in the database, and [Agent Gateway](https://github.com/janhzarmacias/Agent-Gateway), controlled execution of actions.

[MIT](LICENSE) license.
