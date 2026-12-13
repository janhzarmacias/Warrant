# ADR 009: Hashes encadenados y base de solo anexar

**Estado:** aceptado (2026-12-12)

**Contexto.** Hay que detectar que alguien cambió un evento pasado.

**Decisión.** Cada evento incluye el hash del anterior; disparadores impiden `UPDATE`, `DELETE` y `TRUNCATE`; `verify()` recorre la cadena. El Gateway mantiene su propio registro encadenado.

**Alternativas.** *Solo permisos de base:* no prueban nada a posteriori. *Servicio externo de registro inmutable:* mejor garantía, infraestructura que la demo no puede exigir.

**Consecuencias.** Bien: simple y verificable. Mal: el dueño de la base puede quitar los disparadores y **reescribir toda la cadena**, o recortar el final; solo se detecta si `head()` se publica fuera. En la demo la aplicación se conecta como dueña de la base.
