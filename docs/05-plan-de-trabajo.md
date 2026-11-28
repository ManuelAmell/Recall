# Plan de trabajo (3 h 20 min de desarrollo, 4 personas)

Tiempo oficial (ver [00-reglas-hackathon.md](00-reglas-hackathon.md)): **10:40–12:30** + **13:00–14:30**, entrega a las **14:50** y presentación desde las 14:50.
El código se escribe **solo** dentro de ese tiempo. Todo lo de `docs/` ya está hecho: nadie lo redacta durante el evento.

**Roles**
- **A — Backend/datos**: esquema, store, `policy.py`, versionado (commit/diff/revert) y API REST.
- **B — IA/MCP**: gateway LLM, prompt de extracción, pipeline, recall con citas y MCP.
- **C — Frontend**: panel (grafo, diff con revert, disputas, modo jurado y métricas).
- **D — Benchmark/demo/entrega**: baselines, runner, resultados, guion, diapositivas, vídeo y ByteArena.

> **Con 2–3 personas**: D lo absorben B (runner) y C (guion, diapositivas y entrega). El panel se reduce a diff + disputas + modo jurado, sin grafo.

## MVP recortado para 3 h 20 min

| Entra (P0) | Se recorta (P1, solo si sobra tiempo) |
|---|---|
| Extracción de hechos (prompt a) | Prompt de contradicción (b): se usa la regla determinista de cardinalidad + `negated` |
| Contradicción determinista → cierre temporal | Ciclo de sueño (dedup, olvido, resúmenes) |
| Política de confianza + disputa + rechazo por inyección | Deslizador de tiempo (queda `valid_at` por MCP/REST) |
| Commits, diff y revert | `state_as_of` por commit |
| Recall con citas validadas (prompt c) | Juez LLM (se usa `must_contain`/`must_not_contain`) |
| MCP: `remember`, `recall`, `list_disputes` | Resto de tools MCP |
| Panel: grafo simple, diff + revert, disputas, modo jurado | Métricas en vivo (van a la diapositiva desde el runner) |
| Benchmark: 10 casos frente a RAG simple y contexto completo | 25 casos, Graphiti/Mem0 |

## Cronograma

| Hora | A — Backend | B — IA/MCP | C — Frontend | D — Bench/demo |
|---|---|---|---|---|
| **10:00–10:40** (apertura) | Escuchar los criterios. Confirmar roles. Repo público creado y todos con acceso. Revisar `.env` y la API key (sin escribir código) | | | |
| **10:40–11:10** | `pyproject` + `001_init.sql` + modelos Pydantic | Gateway LLM (`live` + `record`/`replay`) | Vite + React + TS, layout y `types.ts` desde el contrato, mocks | Baseline RAG (BM25 top-5) + contexto completo |
| **11:10–11:50** | `policy.py` con TDD (C07–C10 como tests) + store | Prompt (a) + extracción sobre los episodios de C01, C07 y C08 | Diff + tarjeta de disputa con mocks | Runner: ingesta por caso aislada + `must_contain` |
| **11:50–12:30** | Versionado: commit + diff + revert (TDD). API `/episodes`, `/diff`, `/commits/{id}/revert`, `/disputes` | Pipeline: extracción → entidades → regla de contradicción → policy → commit | Grafo simple (`react-force-graph-2d`) + conexión a `/graph` | Runner contra RAG y contexto completo (Recall con stub) |
| **🏁 12:30** | **Hito 1**: un episodio entra por REST, la contradicción cierra el viejo y el ataque de C07 queda en disputa. **Si no se cumple → recorte de emergencia (abajo)** | | | |
| 12:30–13:00 | Almuerzo (descanso real: la tarde es intensa) | | | |
| **13:00–13:40** | `/graph`, `/recall` (endpoint), `/demo/reset` + seed de demo | Recall: FTS5 + prompt (c) + validación de citas. MCP `remember`/`recall`/`list_disputes` | Modo jurado (episodio + pregunta) y conexión a la API real | **Corrida 1** del benchmark con Recall real |
| **13:40–14:00** | Bugs de la corrida 1 | Bugs de la corrida 1 + probar el MCP en Claude Code | Pulido para el proyector (tema oscuro) | Diapositivas con estructura y tabla vacía |
| **🔒 14:00** | **Congelación de funciones.** Desde aquí, solo bugs y demo | | | |
| **14:00–14:15** | Grabar el caché (`record`) del guion completo | Corrida final del benchmark → `benchmark/results/` | Capturas para el README | Tabla de resultados en las diapositivas (generada por el runner) |
| **14:15–14:30** | Ensayo de la demo ×2 cronometrado (3 × 1 min) + **grabar el vídeo de respaldo** | | | |
| **14:30–14:50** | **Entrega en ByteArena**: repo público verificado en incógnito, evidencia (resultados, tests, vídeo), nombre y descripción. README con "qué se hizo antes y durante" y componentes de terceros | | | |

## Dependencias críticas

```mermaid
flowchart LR
    S[10:40 Esquema] --> P[11:10 policy]
    P --> V[11:50 Versionado]
    G[10:40 Gateway LLM] --> X[11:10 Extracción]
    X --> PI[11:50 Pipeline]
    V --> PI
    PI --> R[13:00 Recall + MCP]
    R --> B1[13:00 Corrida 1]
    BL[10:40 Baselines] --> B1
    PI --> UI[13:00 Panel con API real]
    R --> REC[14:00 Grabar caché]
```

**Camino crítico**: esquema → policy → versionado → pipeline → recall. Si A o B se atascan más de 15 minutos, C o D se suman a desbloquear (C con FastAPI y D con tests).

## Recorte de emergencia (si a las 12:30 no hay Hito 1)

1. El panel se reduce a **modo jurado + lista de hechos coloreada por estado** (sin grafo ni diff visual). El diff se muestra como JSON.
2. El revert queda solo en la API (`curl`) y se demuestra desde la terminal.
3. El MCP se pospone: la demo va por el panel/REST. El MCP se menciona como "conectable" solo si funciona a las 14:00.
4. El benchmark baja a los 5 casos más claros (C01, C04, C07, C08, C10).

**Nunca se recorta**: contradicción con cierre temporal, disputa por confianza, rechazo por inyección, recall con citas y que **funcione en vivo** (regla fundamental del reglamento).

## Rituales
- Sincronización de 3 minutos a las **11:30, 12:30, 13:40 y 14:00**: ¿hito?, ¿bloqueos?, ¿recorte?
- Merge a `main` en cada sincronización. `main` siempre arranca.
