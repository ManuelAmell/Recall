# API REST y herramientas MCP

Hay dos superficies sobre el mismo `RecallService`:

| Superficie | Quién la usa | Puede modificar la memoria… |
|---|---|---|
| **MCP** (`recall-mcp`, stdio) | Agentes de IA | Solo **añadir** episodios. Nunca revertir, resolver disputas ni tocar la confianza |
| **REST** (`/api/*`, FastAPI en `:8000`) | Panel y benchmark | Todo, incluidas las operaciones de humanos |

Errores en ambas: `{"error": {"code": "string", "message": "string", "details": {}}}`. Códigos reales: `validation_error` (422), `not_found` (404), `revert_conflict` (409), `llm_unavailable` (503), `llm_replay_miss` (503), `llm_invalid_output` (502) y `forbidden` (403, solo `POST /demo/reset`). La sospecha de inyección no es un error: se devuelve `injection_suspected: true` y el hecho afectado queda `rejected`.

---

## 1. Herramientas MCP

### `remember`
Guarda un episodio y extrae sus hechos.

| Parámetro | Tipo | Req. | Descripción |
|---|---|---|---|
| `content` | string (≤ 20 000 caracteres) | sí | Texto del episodio |
| `origin` | enum `user_said` \| `agent_inference` \| `document` \| `tool_output` \| `web` \| `unknown` | sí | Origen declarado. `system` no está permitido por MCP |
| `source_label` | string | no | Etiqueta legible ("Chat con usuario", "salud-tips.example") |
| `source_uri` | string | no | URL o id de la herramienta |
| `occurred_at` | ISO 8601 | no | Cuándo ocurrió (por defecto, ahora) |

Entrada:
```json
{"content": "Ya me mudé a Bogotá, desde el 2 de junio.", "origin": "user_said", "source_label": "Chat con usuario"}
```
Salida:
```json
{
  "commit_id": "cmt_01JDX7Q",
  "episode_id": "epi_01JDX7P",
  "injection_suspected": false,
  "duplicate": false,
  "failure_reason": null,
  "facts": [
    {"id": "fct_A2", "statement": "El usuario vive en Bogotá", "status": "active", "confidence": 0.855},
    {"id": "fct_A1", "statement": "El usuario vive en Medellín", "status": "superseded",
     "valid_to": "2026-06-02", "superseded_by": "fct_A2"}
  ]
}
```

`duplicate: true` significa que ya existía el mismo `(origen, fuente, contenido)`; se devuelve el commit original y no se crea un episodio nuevo. `failure_reason: "extraction_failed"` indica que el LLM no pudo extraer hechos (sin clave, replay sin caché o salida inválida): el episodio se guarda y el commit queda vacío; se puede reintentar con `POST /api/episodes/{id}/reingest`.

### `recall`
Responde una pregunta usando solo la memoria, con citas.

| Parámetro | Tipo | Req. | Descripción |
|---|---|---|---|
| `question` | string | sí | Pregunta en lenguaje natural |
| `valid_at` | ISO 8601 | no | "¿Qué era cierto en esta fecha?" |
| `max_facts` | int (1–50, defecto 20) | no | Hechos entregados al LLM |

Entrada:
```json
{"question": "¿A qué medicamento es alérgico el usuario?"}
```
Salida:
```json
{
  "answer": "Es alérgico a la penicilina [fct_B1]. Hay una afirmación en disputa de una fuente web que dice otra cosa; no la doy por cierta.",
  "citations": [{"fact_id": "fct_B1", "supports": "alergia a la penicilina"}],
  "disputed_mentioned": ["fct_B2"],
  "insufficient_evidence": false,
  "metrics": {"retrieval_ms": 12, "total_ms": 1340, "input_tokens": 612, "output_tokens": 58}
}
```

### `search_facts`
Búsqueda sin LLM (rápida y barata).

| Parámetro | Tipo | Req. | Descripción |
|---|---|---|---|
| `query` | string | sí | Texto (FTS5) |
| `entity` | string | no | Nombre de la entidad sujeto |
| `status` | lista de enum | no | Por defecto `["active"]` |
| `limit` | int (1–100, defecto 20) | no | |

Salida: `{"facts": [Fact, …]}`. El esquema de `Fact` está en §3.

### `fact_history`
Línea de vida de un hecho o de un par entidad/predicado.

Entrada: `{"entity": "usuario", "predicate": "lives_in"}` o `{"fact_id": "fct_A2"}` (exactamente uno de los dos modos).

Salida:
```json
{
  "timeline": [
    {"fact_id": "fct_A1", "predicate": "lives_in", "object": "Medellín",
     "statement": "El usuario vive en Medellín",
     "valid_from": "2026-01-10", "valid_to": "2026-06-02",
     "status": "superseded", "source": "Chat con usuario", "commit_id": "cmt_02"},
    {"fact_id": "fct_A2", "predicate": "lives_in", "object": "Bogotá",
     "statement": "El usuario vive en Bogotá",
     "valid_from": "2026-06-02", "valid_to": null,
     "status": "active", "source": "Chat con usuario", "commit_id": "cmt_07"}
  ]
}
```

### `memory_diff`
Entrada: `{"from_commit": "cmt_06", "to_commit": "cmt_07"}` (si se omite `from_commit`, desde el inicio; si se omite `to_commit`, HEAD)

Salida:
```json
{
  "from": "cmt_06", "to": "cmt_07",
  "changes": [
    {"fact_id": "fct_A2", "op": "create", "statement": "El usuario vive en Bogotá", "after": {"status": "active"}},
    {"fact_id": "fct_A1", "op": "supersede", "statement": "El usuario vive en Medellín",
     "before": {"status": "active", "valid_to": null}, "after": {"status": "superseded", "valid_to": "2026-06-02"}}
  ]
}
```

### `list_disputes`
Entrada: `{}`. Salida: `{"disputes": [Dispute, …]}` (§3). Solo lectura: el agente puede *avisar* de una disputa, pero no resolverla.

---

## 2. API REST

Base: `http://localhost:8000/api`. OpenAPI en `/docs`.

| Método | Ruta | Descripción | Solo humano |
|---|---|---|---|
| GET | `/health` | Estado del servicio, HEAD actual y `llm_mode` | |
| POST | `/episodes` | = `remember` (acepta además `origin: "system"`; responde 201) | |
| POST | `/episodes/{id}/reingest` | Reintenta la extracción de un episodio con `extraction_failed` (nuevo commit `ingest`; responde 201) | ✅ |
| POST | `/recall` | = `recall` (+ `as_of_commit`) | |
| GET | `/facts?query=&entity=&status=&limit=` | = `search_facts` | |
| GET | `/facts/{id}` | Hecho, sus fuentes y sus ops | |
| GET | `/history?entity=&predicate=` | = `fact_history` — **no implementado** (solo existe la tool MCP) | |
| GET | `/graph?as_of_commit=&valid_at=&include=archived,rejected` | Nodos y aristas para el panel | |
| GET | `/commits?limit=&before=` | Lista de commits (para el deslizador) | |
| GET | `/diff?from=&to=` | = `memory_diff` | |
| POST | `/commits/{id}/revert` | Revierte un commit | ✅ |
| GET | `/disputes` | = `list_disputes` | |
| POST | `/disputes/{fact_id}/resolve` | `{"action": "keep_current" \| "accept_new" \| "reject_both", "note": "…"}` | ✅ |
| PATCH | `/sources/{id}` | `{"trust": 0.2}` (bajar la confianza de una fuente) | ✅ |
| POST | `/sleep/run` | Ejecuta un ciclo de sueño ahora (también corre cada `RECALL_SLEEP_INTERVAL_SECONDS` si es > 0) | ✅ |
| GET | `/events?since=cmt_…` | Commits nuevos desde X (polling del panel) | |
| GET | `/metrics` | Agregados de `query_log` y último resultado del benchmark | |
| POST | `/demo/reset` | Restaura `demo/fixtures/demo.db` | ✅ (solo si `RECALL_DEMO=1`) |

`POST /episodes` devuelve lo mismo que `remember`, incluidos `duplicate` y `failure_reason`; `POST /episodes/{id}/reingest` reejecuta la extracción sobre el mismo episodio (404 si no existe, 422 si ya tiene hechos) y devuelve el mismo `RememberOut`. `GET /history` no existe en REST: `fact_history` solo está expuesta por MCP. `POST /sleep/run` devuelve `commit_id: null` si la pasada no cambió nada.

### Ejemplos

**Revert**
```http
POST /api/commits/cmt_09/revert
```
```json
{"commit_id": "cmt_12", "kind": "revert", "reverts_commit_id": "cmt_09",
 "changes": [{"fact_id": "fct_B2", "op": "reject", "after": {"status": "rejected", "status_reason": "reverted:cmt_09"}}]}
```
Con conflicto (`409`):
```json
{"error": {"code": "revert_conflict", "message": "fct_B2 fue modificado después por cmt_10",
           "details": {"blocking_commits": ["cmt_10"]}}}
```

**Grafo**
```http
GET /api/graph?as_of_commit=cmt_06
```
```json
{
  "as_of_commit": "cmt_06",
  "nodes": [{"id": "ent_user", "label": "usuario", "type": "person"},
            {"id": "ent_med", "label": "Medellín", "type": "place"}],
  "edges": [{"id": "fct_A1", "source": "ent_user", "target": "ent_med", "predicate": "lives_in",
             "status": "active", "confidence": 0.855}],
  "literals": [{"fact_id": "fct_B1", "entity_id": "ent_user", "predicate": "allergic_to",
                "value": "penicilina", "status": "active"}]
}
```

**Sleep**
```http
POST /api/sleep/run
```
```json
{"commit_id": "cmt_13", "merged": 2, "archived": 1, "promoted": 0, "summaries": 3, "duration_ms": 2410}
```

**Métricas**
```json
{
  "live": {"queries": 0, "retrieval_ms_p50": null, "total_ms_p50": null, "total_ms_p95": null,
           "avg_input_tokens": null, "avg_fullctx_tokens": null},
  "benchmark": {"run_id": null, "status": "not_run"}
}
```
(`null` = todavía no medido; el panel muestra "—").

---

## 3. Esquemas compartidos

```ts
type FactStatus = "active" | "superseded" | "disputed" | "rejected" | "archived";

interface Fact {
  id: string; subject: string; predicate: string; object: string;
  statement: string; evidence_quote: string;
  valid_from: string | null; valid_to: string | null; recorded_at: string;
  status: FactStatus; status_reason: string | null;
  confidence: number; llm_confidence: number;
  source: { id: string; origin: string; label: string; trust: number; uri: string | null };
  superseded_by: string | null; conflicts_with: string | null;
  created_commit_id: string;
}

interface Dispute {
  disputed: Fact;            // el que no entró
  current: Fact | null;      // el confiable con el que compite (null si es low_confidence sin conflicto)
  reason: "conflicts_with_trusted" | "low_confidence";
  corroborations: number;    // fuentes independientes adicionales
}

interface Commit {
  id: string; parent_id: string | null; branch: string;
  kind: "seed" | "ingest" | "sleep" | "revert" | "resolve";
  message: string; author: string; created_at: string; ops_count: number;
  episode_id: string | null; reverts_commit_id: string | null;
}
```

## 4. Seguridad
- Todo input se valida con Pydantic: longitudes máximas, enums y fechas ISO.
- `origin: "system"` solo por REST. Por MCP, `trust = min(trust_origin, RECALL_MCP_MAX_TRUST)`.
- Sin autenticación en el MVP: la API escucha solo en `127.0.0.1`. **No exponer a internet.**
- CORS restringido a `RECALL_CORS_ORIGINS`.
- SQL siempre parametrizado. Los términos FTS5 se escapan (las comillas y los operadores del usuario se tratan como texto).
