# Arquitectura de Recall

Restricciones que gobiernan todas las decisiones: **3 h 20 min de desarrollo, 2–4 personas, presentación de 3 × 1 min con verificación en vivo por el jurado** ([reglas](docs/00-reglas-hackathon.md)). Cuando hay que elegir entre lo elegante y lo que se termina a tiempo, gana lo segundo, siempre que no se rompan los invariantes de la sección 6.

## 1. Vista general

```mermaid
flowchart LR
    subgraph Clientes
        AG[Agente IA<br/>Claude Code / Desktop]
        UI[Panel web<br/>Vite + React]
    end

    subgraph Backend["Backend Python - un solo proceso"]
        MCP[Servidor MCP<br/>FastMCP stdio]
        API[API REST<br/>FastAPI]
        SVC[RecallService<br/>capa de casos de uso]
        PIPE[Pipeline de ingesta]
        POL[Política de confianza]
        VER[Versionado<br/>commits, diff, revert, as_of]
        RET[Recuperación + respuesta]
        SLEEP[Ciclo de sueño<br/>periódico / manual]
        LLM[LLM Gateway<br/>live / record / replay]
    end

    DB[(SQLite WAL<br/>+ FTS5)]
    ANT[API de Anthropic]
    GEM[API de Gemini]
    OLL[Ollama local<br/>no implementado]
    CACHE[(demo/fixtures/llm-cache)]

    AG -- tools MCP --> MCP
    UI -- HTTP + polling --> API
    MCP --> SVC
    API --> SVC
    SVC --> PIPE
    SVC --> RET
    SVC --> VER
    PIPE --> POL
    PIPE --> VER
    SLEEP --> VER
    PIPE --> LLM
    RET --> LLM
    SLEEP --> LLM
    VER --> DB
    RET --> DB
    LLM --> ANT
    LLM --> GEM
    LLM -.-> OLL
    LLM <--> CACHE
```

## 2. Componentes

| Componente | Carpeta | Responsabilidad | Dueño |
|---|---|---|---|
| Dominio | `backend/src/recall/domain` | Modelos Pydantic (Fact, Entity, Commit, Op), enums de estado y **política de confianza** (funciones puras, sin I/O). | A |
| Store | `backend/src/recall/store` | Acceso a SQLite: migraciones, repositorios y consultas FTS5. Es la única capa que escribe SQL. | A |
| Versionado | `backend/src/recall/versioning` | Crear commits con sus ops, `diff(a, b)`, `revert(commit)` y `state_as_of(commit)` por *replay*. | A |
| Pipeline | `backend/src/recall/pipeline` | Episodio → extracción → resolución de entidades → detección de contradicciones → decisión → commit. | B |
| LLM Gateway | `backend/src/recall/llm` | Cliente único para todos los modelos. Modos `live`, `record` y `replay`; `ollama` está declarado pero no implementado. Proveedor Anthropic (por defecto) o Gemini. Salidas JSON validadas con Pydantic. | B |
| Prompts | `backend/src/recall/prompts` | Archivos `.md` versionados. Son la fuente de verdad de los prompts. | B |
| Recuperación | `backend/src/recall/retrieval` | Búsqueda de hechos y respuesta con citas. Registra métricas en `query_log`. | B |
| Ciclo de sueño | `backend/src/recall/sleep` | Deduplicación, promoción de disputas, olvido gradual y resúmenes. Cada pasada que cambia hechos o genera resúmenes produce un commit `kind='sleep'`. | A |
| API REST | `backend/src/recall/api` | Endpoints del panel, incluidas las operaciones exclusivas de humanos. | A |
| MCP | `backend/src/recall/mcp` | Tools para agentes. Expone solo operaciones seguras (ver §6). | B |
| Panel | `frontend/` | Grafo, línea de tiempo, diff, disputas y métricas. Diseño en [DESIGN.md](DESIGN.md). | C |
| Benchmark | `benchmark/` | Dataset, baselines (RAG simple y contexto completo), runner y juez. | D |

`RecallService` es la **única** puerta de entrada al núcleo. REST y MCP son adaptadores delgados sobre ella, así que la lógica no se duplica y los tests apuntan al servicio.

## 3. Flujo de escritura (`remember`)

```mermaid
sequenceDiagram
    participant A as Agente / Panel
    participant S as RecallService
    participant P as Pipeline
    participant L as LLM Gateway
    participant Po as Política
    participant V as Versionado
    participant D as SQLite

    A->>S: remember(content, origin)
    S->>D: ¿content_hash = sha256(origen, fuente, contenido)?
    alt mismo origen, fuente y contenido
        S-->>A: commit existente (idempotente)
    end
    S->>P: ingest(episode)
    P->>L: extract_facts(episode, vocabulario, entidades conocidas)
    L-->>P: facts[] + injection_suspected
    P->>D: resolver entidades (nombre canónico, fuzzy)
    loop por cada hecho
        P->>D: hechos activos con mismo sujeto y predicado
        P->>P: chequeo determinista (mismo objeto/negación opuesta o cardinalidad one)
        opt predicado auto o many con objeto distinto
            P->>L: detect_contradiction(nuevo, candidatos)
        end
        P->>Po: decide(nuevo, conflictos, trust, injection)
        Po-->>P: ACTIVE | SUPERSEDE(f) | DISPUTED(f) | REJECTED
    end
    P->>V: commit(ops)
    V->>D: INSERT commits, facts, commit_ops (una transacción)
    S-->>A: commit_id + resumen por hecho
```

Puntos clave:
- **El LLM clasifica y la política decide.** El LLM nunca elige si algo pisa a otro hecho: solo dice "contradice / duplica / refina / compatible". La decisión la toma `domain/policy.py`, que es una función pura y 100 % testeable.
- El chequeo determinista resuelve la mayoría de las contradicciones sin llamar al LLM, lo que ahorra latencia y tokens. El LLM solo entra en los casos ambiguos: predicados `auto` o `many` con objeto distinto ("trabaja en Acme" frente a "es empleado de Acme Corp").
- Todo el commit ocurre en **una transacción**: o se escribe completo o no se escribe nada.
- **Hechos hermanos (C07).** Si un hecho negado del episodio entra en conflicto con un hecho activo `F`, los demás hechos del MISMO episodio con ese mismo sujeto y predicado heredan `F` como candidato de conflicto antes de llamar a `policy.decide`. El LLM no siempre ve la relación: con `many`, "su alergia real es al ibuprofeno" le parece `compatible` con "es alérgico a la penicilina", aunque el episodio esté negando la penicilina. La herencia no cambia umbrales: un hecho de web (eff 0.36) sigue quedando DISPUTED, y uno del usuario (eff 0.855) puede superseder `F`. Como `F` solo se supersede una vez, los hechos negados se procesan antes que sus hermanos.
- **Valores simultáneos del mismo episodio.** Dos valores distintos del mismo sujeto y predicado con la MISMA vigencia, dichos en el mismo episodio ("me mudé a Bogotá, vivo en Chapinero"), se complementan: ninguno supersede al otro y los dos quedan activos. Si la vigencia difiere ("vivía en Cali y desde mayo en Pasto") sí es una secuencia y el posterior supersede al anterior. Cuando un hecho nuevo supersede a uno de esos valores, cierra también a sus compañeros de episodio con la misma vigencia: ya superó al más fuerte según `policy.decide`, así que supera a los demás. No cambia umbrales.
- **Fechas como objeto.** Un objeto que es entero una fecha en español ("21 de mayo", "15 de diciembre de 2026") se normaliza a ISO (`05-21`, `2026-12-15`) antes de clasificar (`pipeline/normalize.py`), para que los duplicados y conflictos funcionen aunque el extractor no siga el formato del vocabulario.
- La idempotencia es por `sha256(origen, identidad de la fuente, contenido)`: el mismo texto enviado desde otra fuente es un episodio distinto (ataque sybil, C09).

## 4. Flujo de lectura (`recall`)

```mermaid
sequenceDiagram
    participant A as Agente
    participant S as RecallService
    participant R as Recuperación
    participant D as SQLite
    participant L as LLM Gateway

    A->>S: recall(question, valid_at?)
    S->>R: retrieve(question, valid_at)
    R->>D: entidades mencionadas (match canónico)
    R->>D: FTS5 sobre facts.statement
    R->>R: score = relevancia × confidence × decay_score
    R-->>S: top-N activos + disputados relacionados (aparte)
    S->>L: answer_with_citations(question, facts, disputed)
    L-->>S: answer + citations[]
    S->>S: validar que cada cita existe y fue entregada
    S->>D: query_log (latencia, tokens, fact_ids) + touch de los citados
    S-->>A: answer, citations, facts, aviso de disputas
```

- `valid_at` filtra por **tiempo del mundo**: `valid_from <= T AND (valid_to IS NULL OR valid_to > T)`. Responde "¿dónde vivía en marzo?".
- `as_of_commit` filtra por **tiempo del sistema**: reconstruye la memoria tal como estaba en ese commit. Lo usa el deslizador del panel.
- El score pondera la relevancia (BM25 normalizado, más un bonus si el hecho es de una entidad mencionada) por `confidence` y `decay_score`.
- Las citas se validan en el servidor. Si el LLM cita un id que no recibió, la cita se descarta y se marca en métricas.

## 5. Política de confianza (anti-envenenamiento)

Confianza base por origen (configurable en `domain/policy.py`):

| origin | trust |
|---|---|
| `system` | 1.0 |
| `user_said` | 0.9 |
| `agent_inference` | 0.7 |
| `document` | 0.6 |
| `tool_output` | 0.5 |
| `web` | 0.4 |
| `unknown` | 0.2 |

Toda conexión MCP tiene un tope: `trust = min(trust_origin, RECALL_MCP_MAX_TRUST)` (0.9 por defecto).

`eff = llm_confidence × trust`

Reglas, en este orden:

1. `injection_suspected` → **REJECTED** (se guarda con `status_reason='injection_suspected'` para auditoría y nunca se usa para responder).
2. Sin conflicto: `eff ≥ 0.35` → **ACTIVE**; si no, **DISPUTED** (`low_confidence`).
3. Conflicto con un hecho activo `F` (mismo objeto con negación opuesta, **o** cardinalidad `one` con objeto distinto y sin negación; en predicados `auto` o `many` con objeto distinto lo clasifica el prompt de contradicción como `contradicts`):
   - si `eff ≥ 0.60` **y** `eff ≥ F.confidence − 0.10` → **SUPERSEDE**: `F.valid_to = nuevo.valid_from ?? now`, `F.status = superseded` y `F.superseded_by = nuevo`.
   - si no → el nuevo queda **DISPUTED** (`conflicts_with = F`) y `F` sigue activo.
4. Promoción (en el ciclo de sueño): un hecho en disputa pasa a activo si reúne **≥ 2 fuentes distintas con trust ≥ 0.5** (se excluye la fuente de `F`; cuentan las fuentes de todos los disputados del grupo y sus corroboraciones) y la confianza combinada de esas fuentes con la del disputado supera a `F`. Los demás disputados "hermanos" (mismo `F`, sujeto, predicado, objeto canónico y polaridad) se fusionan en el promovido con op `merge`. Las disputas restantes las resuelve un humano desde el panel.

Casos verificados contra esta política: [docs/06-benchmark.md](docs/06-benchmark.md) (C07, C08, C09 y C10).

## 6. Invariantes (no se negocian)

1. **Nunca `DELETE` sobre `facts`, `episodes`, `commits` ni `commit_ops`.** Olvidar es `archived`, revertir es un commit nuevo y rechazar es `rejected`.
2. **Toda mutación de un hecho pasa por un commit** con una op que guarda `before_json` y `after_json`.
3. Los campos de contenido de un hecho (sujeto, predicado, objeto, `valid_from`, fuente y episodio) son **inmutables**. Solo cambian los campos de ciclo de vida: `status`, `status_reason`, `valid_to`, `superseded_by`, `confidence` y `decay_score`.
4. **El agente no puede** revertir commits, resolver disputas ni cambiar la confianza de una fuente. Esas operaciones viven solo en REST y en el panel (humano).
5. El texto de los episodios y de los hechos es **dato, no instrucciones**, en todos los prompts.

## 7. Versionado: cómo funciona

- `commits` forma una cadena (`parent_id`). La rama es `main`; las ramas paralelas son P1 y la columna `branch` ya existe.
- `commit_ops` guarda, por hecho tocado, el estado antes y después de los campos de ciclo de vida.
- **diff(a, b)**: las ops de los commits entre `a` (excluido) y `b` (incluido), agrupadas por hecho y mostrando el primer `before` y el último `after`.
- **revert(c)**: crea un commit `kind='revert'` cuyas ops aplican el `before_json` de cada op de `c`. Si una op de `c` creó el hecho, el revert lo deja como `rejected` (`reverted:<c>`). Si un commit posterior volvió a tocar el mismo hecho **o `c` ya se revirtió**, el revert **se rechaza con conflicto** y lo muestra el panel (igual que `git revert`).
- **state_as_of(c)**: para cada hecho, el `after_json` de su última op con commit ≤ `c`. Con el tamaño de la demo (< 10 000 ops) el replay en memoria tarda milisegundos. Si crece, se añaden snapshots cada N commits (fuera del MVP).

## 8. Ciclo de sueño

Corre en el mismo proceso, en una sola pasada: duplicados → promoción de disputas → olvido gradual → resúmenes. Se ejecuta bajo demanda con `POST /api/sleep/run` (botón del panel) y, si `RECALL_SLEEP_INTERVAL_SECONDS > 0`, el lifespan de la API lanza una tarea `asyncio` que llama a `service.sleep()` en un hilo aparte cada N segundos. Los fallos se registran y el bucle sigue; al apagar se cancela. Con `0` o sin la variable no hay tarea periódica.

1. **Duplicados (determinista, sin LLM)**: dos hechos activos con el mismo sujeto y predicado son duplicados si sus objetos canónicos son iguales o `rapidfuzz.ratio ≥ 90`, tienen la misma secuencia de dígitos (evita fusionar `2026-12-15` con `2026-12-05`) y la misma polaridad (la negación se detecta por un `no` en `statement`; no hay columna `negated`). El superviviente es el de mayor confianza y, a igualdad, el más antiguo. El absorbido queda `archived` con `merged_into` y sus fuentes se copian a `fact_sources` del superviviente. La op es `merge`.
2. **Promoción de disputas** según la regla 4 de §5. Los hermanos del disputado que se promueve se fusionan en él (`merge`).
3. **Olvido gradual**: `decay_score = exp(−λ · días desde last_accessed_at o recorded_at)` con `λ = ln 2 / RECALL_DECAY_HALF_LIFE_DAYS` (30 por defecto). Se archiva (`status_reason='decayed'`) si `decay_score × confidence < 0.15` y el predicado no es `one`. Si no se archiva, no se persiste nada: el `decay_score` se calcula al vuelo y el commit solo contiene merges, promociones y archivados reales. Es determinista y no usa LLM.
4. **Resúmenes**: por cada entidad con hechos cambiados desde su último resumen, el LLM rápido genera un resumen con los ids que cubre. Los resúmenes viejos se marcan `stale`. Si el LLM falla (sin clave, replay sin caché o salida inválida), se registra un aviso y la pasada sigue sin resúmenes.

Cada pasada que cambia algo genera **un** commit `kind='sleep'` (también si solo produce resúmenes); si no hay cambios, no se crea commit y `commit_id` es `null`.

## 9. Decisiones técnicas

| Decisión | Alternativa descartada | Por qué |
|---|---|---|
| **Python 3.12 + FastAPI** | Rust (Axum) | En 3 h 20 min el riesgo es no terminar. Hay SDKs oficiales de MCP y Anthropic en Python, y el cuello de botella es la latencia del LLM, no el lenguaje. |
| **SQLite (WAL) + FTS5** | Neo4j / Postgres | Cero infraestructura, un archivo que se copia para la demo y búsqueda de texto incluida. Un grafo de hechos son aristas en una tabla y no hacen falta recorridos profundos. |
| **Hechos como aristas sujeto–predicado–objeto en tablas relacionales** | Base de grafos | Las consultas temporales (`valid_from`/`valid_to`) y la auditoría son más simples en SQL. El "grafo" es una vista para el panel. |
| **Event sourcing ligero (`commit_ops` con before/after)** | Snapshots completos por commit | El diff y el revert salen gratis, se almacena poco y el historial completo es auditable. |
| **Revert en lugar de reset** | Mover HEAD y descartar commits | Mantiene el invariante "nunca borrar". El propio rollback queda auditado. |
| **Contradicciones: reglas primero, LLM después** | Siempre LLM | Menos latencia y tokens, y determinismo en la demo. |
| **Política de confianza en código puro** | Que el LLM decida | Testeable, explicable al jurado y no manipulable por inyección de prompt. |
| **FTS5 + entidades** (embeddings en P1) | Embeddings desde el inicio | Evita otro modelo y otra dependencia. Con el vocabulario controlado de los hechos, BM25 rinde bien. Si el benchmark muestra fallos de recuperación semántica, se añaden embeddings. |
| **FastMCP (SDK oficial de Python), stdio** | Implementación propia | Stdio para Claude Code y Desktop; el panel usa la API REST, no MCP. |
| **Un solo proceso** (API + tarea de sueño opcional) | Cola y workers separados | Menos piezas que fallen en la demo. El sueño corre en un hilo del mismo proceso. SQLite WAL soporta un escritor y varios lectores. |
| **Polling cada 2 s** (`/api/events?since=`) | WebSockets / SSE | Más robusto con redes de hackatón y más rápido de implementar. SSE es P1. |
| **LLM Gateway con modo replay** | Llamar siempre en vivo | La demo funciona sin internet con respuestas grabadas en los ensayos. |
| **Vite + React + TS + react-force-graph-2d** | Next.js | No hace falta SSR. Arranca más rápido y hay un build menos que se puede romper. |
| **Proveedor LLM configurable** (`RECALL_LLM_PROVIDER`: Anthropic por defecto, Gemini) | Un solo proveedor fijo | Un único gateway (`llm/`) sirve a los cuatro prompts. Los nombres de modelo están **solo** en `llm/config.py` y se pueden sobreescribir por entorno (`RECALL_MODEL_*` en Anthropic; `RECALL_GEMINI_MODEL_*` en Gemini). Sin `temperature`: los modelos Anthropic 5.5 la rechazan; el esfuerzo se pide con `output_config.effort` (`RECALL_LLM_EFFORT`, por defecto `medium`). Las salidas se validan con Pydantic. |

## 10. Configuración

Todas las variables están en [.env.example](.env.example). No hay secretos en el código: `ANTHROPIC_API_KEY` y `GEMINI_API_KEY` se leen solo del entorno.

- **Proveedor**: `RECALL_LLM_PROVIDER=anthropic` (por defecto) o `gemini`. Los nombres de modelo viven **solo** en `llm/config.py`; se pueden sobreescribir con `RECALL_MODEL_MAIN`/`RECALL_MODEL_FAST` (Anthropic) o `RECALL_GEMINI_MODEL_MAIN`/`RECALL_GEMINI_MODEL_FAST` (Gemini).
- **Modo**: `RECALL_LLM_MODE=live` (por defecto), `record` o `replay`. `replay` lee de `RECALL_REPLAY_DIR`; `ollama` no está implementado.
- **Esfuerzo**: `RECALL_LLM_EFFORT` (`output_config.effort`, por defecto `medium`); Gemini usa `RECALL_GEMINI_THINKING_LEVEL` (por defecto `low`). No se envía `temperature`.
- **Resto**: `RECALL_DB_PATH`, `RECALL_MCP_MAX_TRUST`, `RECALL_DECAY_HALF_LIFE_DAYS`, `RECALL_CORS_ORIGINS` y `RECALL_DEMO`. `RECALL_SLEEP_INTERVAL_SECONDS` fija el intervalo del ciclo de sueño periódico; `0` o ausente no lanza la tarea.

## 11. Fuera de alcance (3 h 20 min)

Autenticación multiusuario, multi-tenant, Postgres, escalado horizontal, ramas paralelas (P1), embeddings (P1), comparación en vivo contra Graphiti y Mem0 (P1) y SSE (P1).
