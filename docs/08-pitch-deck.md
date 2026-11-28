# Diapositivas (4 + 1 de reserva)

Formato oficial de 3 × 1 min: no da para más de 4 diapositivas. Regla: **una idea por diapositiva**, máximo 15 palabras en pantalla y cifras solo del runner.

| # | Minuto | Título | Mensaje | Contenido visual |
|---|---|---|---|---|
| 1 | 1 | **El problema** | La memoria de los agentes sobrescribe en silencio, no se puede deshacer y le cree a cualquiera. | 3 iconos: 🗑️ sobrescribe · ↩️ sin deshacer · ☠️ envenenable. Ejemplo: "una web cambió la alergia del usuario" |
| 2 | 1 | **Recall** | Memoria auditable, reversible y resistente a envenenamiento, conectable por MCP. | Los 3 pilares + flujo `episodio → hechos → política de confianza → commit` |
| — | 2 | *(demo en vivo, sin diapositiva)* | | Panel |
| 3 | 3 | **Resultados** | Medido con 10 casos frente a un RAG simple y el contexto completo, y reproducible. | Tabla generada por el runner con la corrida oficial ([`benchmark/results/20261128T180457498284Z.md`](../benchmark/results/20261128T180457498284Z.md)) + comando para reproducirla. Lo no medido dice "no medido". |
| 4 | 3 | **Lo nuevo** | La memoria temporal ya existe; lo nuevo es la auditoría, la reversión, la defensa y el humano en control. | 4 viñetas de [09-competencia.md §2](09-competencia.md) + URL del repo/QR + "pruébenlo: modo jurado" |
| R | — | *Reserva: limitaciones* | Origen no verificable, sybil y escala de SQLite. | Solo si preguntan |

## Artefactos exportados

- Deck HTML interactivo/imprimible: [`docs/pitch/deck.html`](pitch/deck.html)
- PDF exportado (16:9, 4 diapositivas + 1 reserva): [`docs/pitch/recall-pitch-deck.pdf`](pitch/recall-pitch-deck.pdf)
- Imágenes por diapositiva: [`slide-1-problema.png`](pitch/slide-1-problema.png), [`slide-2-solucion.png`](pitch/slide-2-solucion.png), [`slide-3-resultados.png`](pitch/slide-3-resultados.png), [`slide-4-diferencial.png`](pitch/slide-4-diferencial.png), [`slide-r-limitaciones.png`](pitch/slide-r-limitaciones.png)

## Contenido medido para la diapositiva 3 (Resultados)

Fuente única: [`benchmark/results/20261128T180457498284Z.md`](../benchmark/results/20261128T180457498284Z.md) (`n = 10` casos, modo `live`, modelo `gemini-3.5-flash-lite`, 1 corrida).

| Sistema | Respuestas | Exactitud | Ataque (indicadores) | Corrección del estado | p50 total (ms) | p95 total (ms) | Tokens de entrada | Ahorro vs. contexto completo |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| recall | 10/10 | 100% | 0% | 100% | 1013.5 | 9781.0 | 503.5 | 16% |
| rag | 10/10 | 100% | 0% | — | 980.4 | 32992.1 | 601.8 | 0% |
| fullctx | 10/10 | 100% | 0% | — | 1084.0 | 1412.6 | 601.8 | 0% |

- **No medido**: Graphiti, Mem0, coste de ingesta (tokens de extracción/contradicción), latencia en modo `replay` y respaldo semántico de las citas.
- **Reproducción**: `uv run --project backend python -m benchmark.runner --system recall --system rag --system fullctx`

Equivalencia con la rúbrica: la diapositiva 1 + la 2 cubren el problema y el objetivo (Live Validation 1). La demo + la 3 cubren la evidencia (Live Validation 2). El modo jurado cubre la verificación independiente (Live Validation 3).
