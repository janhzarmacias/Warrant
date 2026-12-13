# ADR 012: Sin modelos en los agentes, por ahora

**Estado:** reemplazado en parte (2026-12-12): el modelo es opcional

**Contexto.** La especificación prevé modelos con enrutamiento por costo. El flujo actual se resuelve con reglas, y quien evalúa el proyecto debe poder ejecutarlo sin claves.

**Decisión.** Ningún agente de Warrant llama a un modelo. El presupuesto, los precios por invocación y las métricas de costo quedan preparados (`policies/budget.yaml`). El primer candidato es Triage, con un modelo pequeño y las reglas como respaldo.

**Alternativas.** *Un modelo para todo* o *enrutamiento por dificultad:* requieren suites con texto variado y un juez calibrado que no existen.

**Consecuencias.** Bien: determinista y sin costo. Mal: **costo medio de 0 USD no informa nada**, la clasificación es frágil y las latencias no representan un sistema con LLM.

## Revisión: modelo opcional en Triage, Riesgo y Comunicación

Con `MODEL_NAME` configurado, esos tres agentes usan un modelo y las reglas quedan de respaldo; sin él, nada cambia. El modelo no decide montos, no baja el riesgo y no tiene herramientas. El texto del cliente llega a Triage y Riesgo delimitado como dato; Comunicación sigue sin recibirlo. Las reglas, ampliadas después, aciertan 65 % en 80 textos que no se usaron para escribirlas (antes 42 %).

Pendiente: medir con un modelo real; calibrar con textos escritos por otras personas; la protección del mensaje es heurística y puede dejar pasar una redacción engañosa; Política depende del modelo que se configure en Clearance; Azure aún no pasa estas variables.

## Revisión: similitud local como opción intermedia

**Contexto.** Las reglas aciertan entre 57 % y 65 % sobre redacciones nuevas. **Decisión.** Con `WARRANT_TRIAGE=similitud`, lo que las reglas no reconocen se compara con ejemplos usando `multilingual-e5-small` local (84 % en 80 textos nuevos). Solo se paga sin persona cuando reglas y ejemplos coinciden con claridad. **Alternativa.** Un modelo generativo: mejor comprensión, pero exige clave y costo por caso. **Consecuencias.** Bien: sin claves y sin enviar texto fuera. Mal: descarga de unos 450 MB, más aprobaciones humanas, el margen se eligió con datos sintéticos, y la imagen de Docker no incluye esta dependencia.

El control de confirmación no se aplica a la clasificación de un modelo generativo (`MODEL_NAME`): queda por decidir cuando se mida.

## Medición con un modelo real (2026-12-13)

`gpt-6-luna` acertó 74 de 80 reclamos (92 %) sin mandar a reembolso ninguno que debiera ver una persona, con mediana de 1 s. Las reglas, 46. Una sola ejecución con datos sintéticos.

**Actualización del mismo día.** Con modelo, se paga sin persona solo si el modelo declara estar seguro y las reglas no ven otra causa. Sobre 160 reclamos: 91 % de aciertos, 106 de 120 válidos pagables sin persona y 1 mal clasificado que también lo sería (una tarjeta de regalo sin código, tomada como entrega tardía).

**Sigue abierto:** la certeza la declara el propio modelo, así que no es una señal independiente.
