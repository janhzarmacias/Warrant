# ADR 007: Estado en tablas (PostgreSQL; SQLite en local)

**Estado:** aceptado (2026-12-12)

**Contexto.** Un caso debe retomarse tras un reinicio sin repetir lo ya hecho.

**Decisión.** Una tabla de casos con transiciones permitidas y otra con la salida de cada paso. Reanudar lee lo guardado y ejecuta solo lo que falta. SQLAlchemy permite SQLite para pruebas y PostgreSQL en compose.

**Alternativas.** *Motor de flujos durables:* resuelve esto y más, con infraestructura considerable. *Event sourcing:* la auditoría ya da el historial; derivar de ella el estado mezclaría dos responsabilidades.

**Consecuencias.** Bien: simple e inspeccionable. Mal: la reanudación la dispara una petición (`/resume`), no hay un proceso que recoja casos huérfanos, y el cierre por caso usa un candado en memoria: **una sola réplica**.
