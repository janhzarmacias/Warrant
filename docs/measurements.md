# Mediciones (versión 0.3)

Generado por `scripts/loadtest.py` el 2026-12-12: 40 casos de ruta automática, 4 a la vez, Windows AMD64, Docker local. 40 reembolsados.

| Métrica | Resultado | Meta |
|---|---|---|
| Caso automático, p50 | 1.415 s | — |
| Caso automático, p95 (RNF-05) | 2.019 s | < 20 s |
| Caso automático, máximo | 2.037 s | — |
| Paso de reembolso con decisión del Gateway, p95 (RNF-06) | 107.2 ms (40 muestras) | < 400 ms |
| Casos por segundo | 1.9 | — |
| Costo medio por caso (RNF-09) | 0.0 USD | medido y publicado |

Sin modelos: estas latencias no dicen nada sobre un sistema con LLM. Es una prueba ligera en una sola máquina, no un ensayo de capacidad.
