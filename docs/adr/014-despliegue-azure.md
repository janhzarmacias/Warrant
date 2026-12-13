# ADR 014: Referencia en Azure con Container Apps

**Estado:** propuesto (la plantilla compila; sin desplegar)

**Contexto.** Se quiere mostrar el camino a un entorno empresarial sin operar un clúster.

**Decisión.** Container Apps con Bicep, API Management delante, Key Vault, Entra ID y Application Insights.

**Alternativas.** *AKS:* más control y mucho más que operar. *Functions:* el Gateway guarda estado y la cadena de auditoría, mal ajuste con ejecución efímera.

**Consecuencias.** Bien: poco que administrar. Mal: el Gateway con SQLite queda en una réplica sin estado durable; para producción necesita PostgreSQL.
