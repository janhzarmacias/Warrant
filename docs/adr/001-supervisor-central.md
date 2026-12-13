# ADR 001: Supervisor central

**Estado:** aceptado (2026-12-12)

**Contexto.** Un reclamo recorre varios agentes y puede terminar moviendo dinero. Hay que saber en todo momento en qué paso está y reanudarlo tras una caída.

**Decisión.** Un supervisor con una máquina de estados explícita invoca a cada agente; los agentes no se llaman entre sí.

**Alternativas.** *Pares:* más flexible, pero el estado queda repartido y la cadena de delegación puede crecer sin control. *Híbrido:* dos modelos que probar sin un caso que hoy lo pida.

**Consecuencias.** Bien: un solo lugar para estados, reintentos, escalamiento y delegación; cadena corta. Mal: el supervisor es punto único de fallo y conoce el orden del flujo; un flujo nuevo exige cambiarlo.
