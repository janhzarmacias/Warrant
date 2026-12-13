# ADR 006: Políticas deterministas, dobles y versionadas

**Estado:** aceptado (2026-12-12)

**Contexto.** El texto del cliente y las salidas de un modelo no son confiables.

**Decisión.** Las reglas de negocio viven en `policies/refunds.yaml`; el Gateway aplica las mismas cifras desde `policies/gateway.yaml` y una prueba impide que diverjan. Sobre 100 USD Warrant **escala a una persona** y no llama al Gateway; la regla de denegación del Gateway queda como respaldo. Así se concilian la tabla de montos ("escalado") y la regla del Gateway ("se deniega") de la especificación.

**Alternativas.** *Decide el modelo:* manipulable por inyección. *Motor externo (OPA, Cedar):* otra pieza que operar para pocas reglas.

**Consecuencias.** Bien: comprobable al 100 %. Mal: cifras en dos archivos; Clearance aporta la cita (POL-WAR-001) pero no los umbrales (su SOP-003 habla de créditos de hasta 100 USD sin aprobación, más permisivo que los 25 USD de aquí).
