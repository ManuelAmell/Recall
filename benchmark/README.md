# benchmark

Plan completo: [docs/06-benchmark.md](../docs/06-benchmark.md).

```
dataset/cases.jsonl   10 casos completos (los que se usan en el evento; la tabla de 25 está en docs/06)
baselines/            rag_bm25.py (top-k=5), fullctx.py (todo el historial en el prompt)
runner/               runner.py (aislado por caso y sistema), judge.py, report.py
results/              resultados agregados (JSON + tabla .md). Las corridas crudas van en results/raw/ (ignorado)
```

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
