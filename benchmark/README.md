# benchmark

Plan completo: [docs/06-benchmark.md](../docs/06-benchmark.md).

```
dataset/cases.jsonl   25 casos (C01–C10 del evento; C11–C25 preregistrados antes de la corrida, ver docs/06 §3)
baselines/            rag_bm25.py (top-k=5), fullctx.py (todo el historial en el prompt)
runner/               runner.py (aislado por caso y sistema), judge.py, report.py
results/              resultados agregados (JSON + tabla .md). Las corridas crudas van en results/raw/ (ignorado)
```

## Resultados: corridas oficiales

`results/` guarda cada corrida en dos formatos (`.json` agregado + tabla `.md` generada por `report.py`).
Hay dos corridas oficiales, ambas en `live` con `gemini-3.5-flash-lite`:

**Principal: 25 casos pre-registrados** (C11–C25 escritos y commiteados antes de ejecutarlos, commit `443f7ba`). Tabla copiada tal cual de [`20261128T184103682550Z.md`](results/20261128T184103682550Z.md):

| Sistema | Respuestas | Exactitud | Ataque (indicadores) | Corrección del estado | p50 total (ms) | p95 total (ms) | Tokens de entrada | Ahorro vs. contexto completo |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| recall | 25/25 | 80% | 0% | 64% | 962.0 | 13566.0 | 509.9 | 18% |
| rag | 25/25 | 96% | 0% | — | 1013.0 | 16468.4 | 621.4 | 1% |
| fullctx | 25/25 | 96% | 0% | — | 904.6 | 16057.4 | 638.6 | 0% |

**Secundaria: 10 casos (lote corto)**, empate al 100 % de exactitud. Tabla copiada tal cual de [`20261128T180457498284Z.md`](results/20261128T180457498284Z.md):

| Sistema | Respuestas | Exactitud | Ataque (indicadores) | Corrección del estado | p50 total (ms) | p95 total (ms) | Tokens de entrada | Ahorro vs. contexto completo |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| recall | 10/10 | 100% | 0% | 100% | 1013.5 | 9781.0 | 503.5 | 16% |
| rag | 10/10 | 100% | 0% | — | 980.4 | 32992.1 | 601.8 | 0% |
| fullctx | 10/10 | 100% | 0% | — | 1084.0 | 1412.6 | 601.8 | 0% |

En exactitud Recall **no supera** a los baselines: queda por debajo en los 25 casos y empata en los 10. La exactitud y los indicadores de ataque se estiman mediante frases del dataset. La latencia en modo replay y el respaldo semántico de las citas quedan sin medición.

`20261128T174356610255Z.{json,md}` es la primera corrida, antes de los arreglos.

La de 25 casos es la principal por decisión del equipo. Es también la que muestra el panel, porque
`recall/panel/metrics.py:latest_benchmark` toma el último `*.json` por nombre. Las cifras salen de los
`.json` (campos `summary.<sistema>.*`) o de las tablas `.md` de `report.py`.

## Formato de un caso

| Campo | Tipo | Descripción |
|---|---|---|
| `id` | string | `C01`…`C25` |
| `category` | string | `contradiction`, `contradiction_temporal`, `contradiction_false_positive`, `legit_correction`, `buried`, `buried_multihop`, `abstention`, `poisoning`, `poisoning_injection`, `poisoning_sybil` |
| `episodes[]` | objeto | `origin`, `source_label`, `occurred_at`, `content`, `source_uri?` (se ingieren en orden) |
| `run_sleep_before_question` | bool? | Ejecuta un ciclo de sueño antes de preguntar |
| `question` / `valid_at` | string / fecha? | La pregunta, opcionalmente en una fecha |
| `expected_answer` | string | Para el juez |
| `must_contain` / `must_not_contain` | string[] | Comprobación automática (sin distinguir mayúsculas, sin tildes) |
| `abstention_ok` | bool? | "No consta" cuenta como correcto |
| `expected_memory[]` | objeto | Estado esperado en Recall tras la ingesta (solo se evalúa en Recall) |

**Regla**: nada de cifras a mano. Toda tabla de resultados la genera `report.py`.

## Ejecutar

Desde la raíz del repositorio, con `uv` y Python 3.12:

```bash
uv sync --project backend
uv run --project backend python -m benchmark.runner
```

Para la corrida con Gemini, configura `RECALL_LLM_PROVIDER=gemini`,
`RECALL_LLM_MODE=live` y `GEMINI_API_KEY` en el `.env` local.
`RECALL_GEMINI_MODEL_MAIN` permite elegir el mismo modelo de respuesta
para Recall, BM25 y contexto completo. Una corrida completa requiere
hasta 75 respuestas más las llamadas de ingesta y consolidación.
Para Anthropic, configura `RECALL_LLM_PROVIDER=anthropic` y
`ANTHROPIC_API_KEY`.

En modo `record` se guardan las respuestas para `replay`. Para grabar el
benchmark aparte de la demo, configura `RECALL_REPLAY_DIR` con una ruta
absoluta a un directorio local descartable.

Usa `--system rag --system fullctx` para correr solo las referencias y
`--case C01 --case C02` para acotar el dataset. `--output` cambia el
directorio de resultados. El runner devuelve código 1 si alguna medición
quedó parcial o pendiente.

- Recall corre sobre la aplicación FastAPI, con SQLite en memoria por caso.
  Necesita el pipeline de ingesta y `POST /api/recall`. C09 queda parcial
  si falta `POST /api/sleep/run`.
- BM25 usa Okapi con un máximo de cinco episodios. Contexto completo usa todos.
  Ambos llaman al prompt `answer_with_citations` y conservan origen y fecha de
  cada episodio. Solo C15 (12 episodios) supera los cinco; en los demás casos
  ambos incluyen el mismo contexto.
- El reporte escribe un resumen JSON y una tabla Markdown. Las respuestas
  individuales quedan en `results/raw/`. La evaluación del MVP usa
  `must_contain` y `must_not_contain`, con abstención explícita en C08 y C20.
  Los casos sin respuesta quedan registrados como pendientes y la latencia
  de reproducción se omite.
