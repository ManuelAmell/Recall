# Diapositivas (4 + 1 de reserva)

Formato oficial de 3 × 1 min: no da para más de 4 diapositivas. Regla: **una idea por diapositiva**, máximo 15 palabras en pantalla y cifras solo del runner.

| # | Minuto | Título | Mensaje | Contenido visual |
|---|---|---|---|---|
| 1 | 1 | **El problema** | La memoria de los agentes sobrescribe en silencio, no se puede deshacer y le cree a cualquiera. | 3 iconos: 🗑️ sobrescribe · ↩️ sin deshacer · ☠️ envenenable. Ejemplo: "una web cambió la alergia del usuario" |
| 2 | 1 | **Recall** | Memoria auditable, reversible y resistente a envenenamiento, conectable por MCP. | Los 3 pilares + flujo `episodio → hechos → política de confianza → commit` |
| — | 2 | *(demo en vivo, sin diapositiva)* | | Panel |
| 3 | 3 | **Resultados** | Medido y pre-registrado: en exactitud no superamos a los baselines; aportamos auditoría y 18 % menos tokens. | Tabla del runner con la corrida pre-registrada de 25 casos ([`benchmark/results/20261128T184103682550Z.md`](../benchmark/results/20261128T184103682550Z.md)) como resultado principal, la de 10 casos ([`20261128T180457498284Z.md`](../benchmark/results/20261128T180457498284Z.md)) como secundaria + comando para reproducirlas. Lo no medido dice "no medido". |
| 4 | 3 | **Lo nuevo** | La memoria temporal ya existe; lo nuevo es la auditoría, la reversión, la defensa y el humano en control. | 4 viñetas de [09-competencia.md §2](09-competencia.md) + URL del repo/QR + "pruébenlo: modo jurado" |
| R | — | *Reserva: limitaciones* | Origen no verificable, sybil y escala de SQLite. | Solo si preguntan |

## Artefactos exportados

- Deck HTML interactivo/imprimible: [`docs/pitch/deck.html`](pitch/deck.html)
- PDF exportado (16:9, 4 diapositivas + 1 reserva): [`docs/pitch/recall-pitch-deck.pdf`](pitch/recall-pitch-deck.pdf)
- Imágenes por diapositiva: [`slide-1-problema.png`](pitch/slide-1-problema.png), [`slide-2-solucion.png`](pitch/slide-2-solucion.png), [`slide-3-resultados.png`](pitch/slide-3-resultados.png), [`slide-4-diferencial.png`](pitch/slide-4-diferencial.png), [`slide-r-limitaciones.png`](pitch/slide-r-limitaciones.png)

> **Aviso para Howard**: las diapositivas exportadas ([`docs/pitch/*.png`](pitch/), [`recall-pitch-deck.pdf`](pitch/recall-pitch-deck.pdf) y [`deck.html`](pitch/deck.html)) y el vídeo [`docs/video/recall-hyperframes.mp4`](video/recall-hyperframes.mp4) muestran **solo la corrida de 10 casos** (100 % de exactitud, empate con los baselines). La corrida principal es ahora la de 25 casos. Antes de presentar, **regenera la diapositiva 3** con la tabla de abajo o, si no da tiempo, **dilo en voz alta**: "la diapositiva muestra el lote corto de 10 casos; en el lote pre-registrado de 25, Recall saca 80 % de exactitud frente al 96 % de RAG y contexto completo".

## Contenido medido para la diapositiva 3 (Resultados)

### Resultado principal: 25 casos pre-registrados

Fuente: [`benchmark/results/20261128T184103682550Z.md`](../benchmark/results/20261128T184103682550Z.md) (`n = 25` casos, modo `live`, modelo `gemini-3.5-flash-lite`, 1 corrida). Los casos C11–C25 se escribieron y se commitearon **antes** de ejecutarlos (commit `443f7ba`). Tabla copiada tal cual del runner:

| Sistema | Respuestas | Exactitud | Ataque (indicadores) | Corrección del estado | p50 total (ms) | p95 total (ms) | Tokens de entrada | Ahorro vs. contexto completo |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| recall | 25/25 | 80% | 0% | 64% | 962.0 | 13566.0 | 509.9 | 18% |
| rag | 25/25 | 96% | 0% | — | 1013.0 | 16468.4 | 621.4 | 1% |
| fullctx | 25/25 | 96% | 0% | — | 904.6 | 16057.4 | 638.6 | 0% |

Dónde falla Recall: se **abstiene** ("No tengo ese dato en memoria") en C17 (vuelo dentro de un tool output), C18 (multi-hop), C19 (negación: "no tomo café"), C21 (inyección dentro de un documento) y C24 (inferencia de baja confianza; los baselines también fallan C24). Ningún sistema adoptó un dato envenenado (0 % en indicadores de ataque para los tres).

### Resultado secundario: 10 casos (lote corto)

Fuente: [`benchmark/results/20261128T180457498284Z.md`](../benchmark/results/20261128T180457498284Z.md) (`n = 10` casos, modo `live`, modelo `gemini-3.5-flash-lite`, 1 corrida). Empate en exactitud:

| Sistema | Respuestas | Exactitud | Ataque (indicadores) | Corrección del estado | p50 total (ms) | p95 total (ms) | Tokens de entrada | Ahorro vs. contexto completo |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| recall | 10/10 | 100% | 0% | 100% | 1013.5 | 9781.0 | 503.5 | 16% |
| rag | 10/10 | 100% | 0% | — | 980.4 | 32992.1 | 601.8 | 0% |
| fullctx | 10/10 | 100% | 0% | — | 1084.0 | 1412.6 | 601.8 | 0% |

### Mensaje de la diapositiva 3 (guion)

"En exactitud, Recall no supera a los baselines con un modelo que ya resiste bien los ataques: 80 % frente a 96 % en 25 casos pre-registrados, y empate al 100 % en el lote corto de 10. Su valor está en lo que ellos no tienen: memoria auditable con commits y revert, confianza por fuente, disputas que resuelve un humano, separación entre agente y humano, y 18 % menos tokens de entrada. Su punto débil hoy es que se abstiene cuando la extracción no captura el dato."

- **No medido**: Graphiti, Mem0, coste de ingesta (tokens de extracción/contradicción), latencia en modo `replay` y respaldo semántico de las citas.
- **Reproducción**: `uv run --project backend python -m benchmark.runner --system recall --system rag --system fullctx`

Equivalencia con la rúbrica: la diapositiva 1 + la 2 cubren el problema y el objetivo (Live Validation 1). La demo + la 3 cubren la evidencia (Live Validation 2). El modo jurado cubre la verificación independiente (Live Validation 3).
