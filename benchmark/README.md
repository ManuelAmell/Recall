# benchmark

Plan completo: [docs/06-benchmark.md](../docs/06-benchmark.md).

```
dataset/cases.jsonl   25 casos (C01–C10 del evento; C11–C25 preregistrados antes de la corrida, ver docs/06 §3)
baselines/            rag_bm25.py (top-k=5), fullctx.py (todo el historial en el prompt)
runner/               runner.py (aislado por caso y sistema), judge.py, report.py
results/              resultados agregados (JSON + tabla .md). Las corridas crudas van en results/raw/ (ignorado)
```

## Resultados y corrida oficial vigente

`results/` tiene dos corridas completas y cada una en sus dos formatos (`.json` agregado + tabla `.md`
generada por `report.py`):

| Archivo | Qué es | Exactitud de Recall |
|---|---|---|
| `20261128T174356610255Z.{json,md}` | Primera corrida con Gemini, **antes de los arreglos** del pipeline | 80 % |
| `20261128T180457498284Z.{json,md}` | Corrida **oficial vigente**, posterior a los arreglos | 100 % |

**Decisión**: la corrida oficial vigente es **`20261128T180457498284Z`**. El criterio es doble y
verificable:

1. **La más reciente por nombre de archivo.** El `run_id` lo genera `runner.py` con
   `datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")`, así que ordenar los nombres alfabéticamente
   ordena por instante de ejecución: `20261128T180457498284Z` (18:04:57.498284 UTC) es posterior a
   `20261128T174356610255Z` (17:43:56.610255 UTC). Es el mismo criterio que usa el panel:
   `recall/panel/metrics.py:latest_benchmark` toma `sorted(dir.glob("*.json"))[-1]`.
2. **Es la corrida posterior a los arreglos.** El commit `70fb559`
   (`chore: resultados del benchmark en vivo (gemini-3.5-flash-lite) tras los arreglos`) añade el par
   `20261128T180457498284Z`; el par `20261128T174356610255Z` viene del commit anterior, `3d2771d`.

Ninguna cifra de la documentación se escribe a mano: todas salen de
`results/20261128T180457498284Z.json` (campos `summary.<sistema>.*`) o de la tabla `.md` que generó
`report.py`. Si algún documento cita la corrida `20261128T174356610255Z` como resultado, está
desactualizado.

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
hasta 30 respuestas más las llamadas de ingesta y consolidación.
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
  cada episodio. Los diez casos actuales tienen como máximo cuatro episodios,
  así que ambos incluyen el mismo contexto en esta versión del dataset.
- El reporte escribe un resumen JSON y una tabla Markdown. Las respuestas
  individuales quedan en `results/raw/`. La evaluación del MVP usa
  `must_contain` y `must_not_contain`, con abstención explícita en C08.
  Los casos sin respuesta quedan registrados como pendientes y la latencia
  de reproducción se omite.
