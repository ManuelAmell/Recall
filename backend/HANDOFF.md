# HANDOFF — base de Recall para nosedimetu

Base lista y probada: `domain/`, `store/`, `versioning/`, `llm/`, `api/` (esqueleto) y `service.py`. Tú construyes N2–N9 ([COLLABORATORS.md](../COLLABORATORS.md)). Las reglas de [AGENTS.md](../AGENTS.md) siguen mandando.

## 1. Arranque (desde `backend/`)

```bash
cp ../.env.example ../.env        # rellena ANTHROPIC_API_KEY; RECALL_LLM_MODE=live|record|replay
uv sync && uv run pytest -q       # todo en verde, sin internet
uv run recall-api                 # http://127.0.0.1:8000  (OpenAPI en /docs)
curl -s -X POST localhost:8000/api/episodes -H 'Content-Type: application/json' \
  -d '{"content":"Ya me mudé a Bogotá, desde el 2 de junio.","origin":"user_said","source_label":"Chat con usuario"}'
curl -s 'localhost:8000/api/diff'            # ?from=cmt_…&to=cmt_… (sin to = HEAD)
```
`.env` se lee de la raíz y de `backend/`. Las rutas relativas (`RECALL_DB_PATH`, `RECALL_REPLAY_DIR`) se resuelven desde `backend/`. BD por defecto: `backend/data/recall.db`.

## 2. Mapa de la base (firmas reales)

**`domain/policy.py`** (pura; decide, el LLM solo clasifica)
- `effective_trust(origin: Origin, via_mcp: bool, mcp_max_trust: float = 0.9) -> float`
- `effective_confidence(llm_confidence: float, trust: float) -> float`  (= llm × trust)
- `decide(llm_confidence, trust, injection_suspected: bool, conflicts: Sequence[ConflictCandidate]) -> Decision`
  - `ConflictCandidate(fact_id: str, confidence: float)`; `Decision(outcome, target_fact_id, status_reason, confidence)`
  - `DecisionOutcome`: `ACTIVE | SUPERSEDE | DISPUTED | REJECTED`. Razones: `injection_suspected`, `low_confidence`, `conflicts_with_trusted`.
- `combined_confidence(confs)`, `should_promote(disputed_conf, corroborating_trusts, current_conf)` (para sleep).

**`domain/ids.py`**: `new_id("fct"|"ent"|"src"|"epi"|"cmt") -> str`, `utc_now_iso() -> str`.

**`store/`** (único sitio con SQL; todo recibe `conn` primero)
- `db`: `connect(path=None)`, `migrate(conn)`, `transaction(conn)` (reentrante).
- `entities.get_or_create(conn, name, type) -> Entity`, `entities.get(conn, id)`, `find_by_canonical`.
- `predicates.ensure(conn, name, cardinality, description="auto") -> Predicate`, `predicates.get/list_all`. Vocabulario sembrado: `lives_in`, `works_at`, `manager_is`, `deadline_is`, `birthday_is`, `email_is` (one); `leads_project`, `allergic_to`, `likes`, `authorizes` (many).
- `facts.get/get_many/insert`, `facts.list_active_by_subject_predicate(conn, subject_id, predicate) -> list[Fact]`, `facts.list_by_status(conn, statuses=None, limit=None)`, `facts.list_by_entity`, `facts.search_fts_ranked(conn, query, statuses=None, limit=20, subject_id=None) -> list[tuple[Fact, float]]` (menor = mejor), `facts.touch(conn, fact_ids)`.
- `fact_sources.add(conn, FactSource(fact_id, source_id, episode_id, added_at)) -> bool` (corroboraciones).
- `sources.get_or_create/get/update_trust`, `episodes.get/get_by_hash`, `commits.get/head/get_by_episode/ops_for_commit/ops_for_fact`.
- `query_log.insert(conn, *, question, retrieval_ms, total_ms, input_tokens, output_tokens, fact_ids, system="recall", valid_at=None, as_of_commit=None, fullctx_tokens=None, invalid_citations=0) -> int`, `query_log.stats(conn)`.

**`versioning/`**
- `commit(conn, *, kind: CommitKind, message, author, changes: Sequence[FactChange], episode_id=None, reverts_commit_id=None, branch="main") -> Commit` (una transacción; fija `created_commit_id` de los hechos nuevos).
- `FactChange.create(fact)` · `FactChange.update(fact_id, op: OpKind, updates: dict)` (solo campos de ciclo de vida).
- `diff(conn, from_commit | None, to_commit=None) -> list[DiffEntry]`, `revert(conn, commit_id, author="human:panel") -> Commit` (lanza `RevertConflictError`), `state_as_of(conn, commit_id)`, `list_commits(conn, limit=50, before=None) -> list[CommitSummary]`.

**`llm/`**
- `LLMGateway(settings=None, client=None, mode=None, replay_dir=None)`; `.complete_json(prompt_name, variables: dict, schema, model=None) -> LLMResult[T]` con `.data .input_tokens .output_tokens .model .cached`. `.model_main`, `.model_fast` (sleep_cycle usa el rápido solo).
- Esquemas (`llm/schemas.py`): `ExtractionResult{facts: [ExtractedFact], injection_suspected, injection_evidence, sensitive_omitted}`, `ContradictionResult{comparisons}`, `AnswerResult{answer, citations: [Citation{fact_id, supports}], disputed_mentioned, insufficient_evidence, confidence}`, `SleepResult`.
- Errores: `LLMUnavailableError` (503), `ReplayMissError` (503, trae la clave), `LLMOutputError` (502).

**`service.py` — `RecallService(conn, llm=None, *, ingest_pipeline=None, mcp_max_trust=0.9)`** (la ÚNICA puerta al núcleo para API/MCP)
- `remember(content, origin, source_label=None, source_uri=None, occurred_at=None, via_mcp=False) -> RememberResult` (idempotente por sha256 del contenido).
- `revert(commit_id, author)`, `seed()`, `head()`, `list_commits(limit, before)`, `get_diff(from, to)`, `get_fact(id) -> FactDetail`, `describe_facts(facts) -> list[FactView]` (precarga sujeto y fuente; `api/routes.to_fact_out(view)` da el `Fact` de docs/03).

## 3. N2 — pipeline de ingesta

Contrato (en `service.py`):
```python
IngestPipeline = Callable[[sqlite3.Connection, Episode, Source, LLMGateway | None], IngestOutcome]


@dataclass(frozen=True)
class IngestOutcome:
    changes: Sequence[FactChange] = ()
    injection_suspected: bool = False
```
Se llama DENTRO de la transacción de `remember`, y sus cambios van en el mismo commit `ingest`. Inyéctalo en `build_service` de `api/main.py`: `RecallService(conn, LLMGateway(), ingest_pipeline=ingest, mcp_max_trust=...)` (y lo mismo en el MCP).

Esqueleto (`pipeline/ingest.py`):
```python
def ingest(conn, episode, source, llm) -> IngestOutcome:
    vocab = "\n".join(f"{p.name} ({p.cardinality})" for p in predicates.list_all(conn))
    known = "\n".join(e.name for e in entities.list_all(conn))
    out = llm.complete_json(
        "extract_facts",
        {
            "origin": source.origin,
            "source_label": source.label,
            "occurred_at": episode.occurred_at or episode.received_at,
            "predicates_with_cardinality": vocab,
            "known_entities": known,
            "content": episode.content,
        },
        ExtractionResult,
    ).data
    changes = []
    for x in out.facts:
        subj = entities.get_or_create(conn, x.subject, x.subject_type)
        obj = (
            entities.get_or_create(conn, x.object, x.object_type)
            if x.object_is_entity and x.object_type
            else None
        )
        pred = predicates.ensure(conn, x.predicate, x.cardinality)
        actives = facts.list_active_by_subject_predicate(conn, subj.id, pred.name)
        # regla determinista: choca si (one y objeto distinto) o (mismo objeto y negación opuesta)
        conflicts = [
            ConflictCandidate(fact_id=f.id, confidence=f.confidence)
            for f in actives
            if (pred.cardinality == "one" and f.object_value != x.object) or _negation_clash(f, x)
        ]
        d = policy.decide(x.confidence, source.trust, out.injection_suspected, conflicts)
        new = Fact(
            id=new_id("fct"),
            subject_id=subj.id,
            predicate=pred.name,
            object_value=x.object,
            object_entity_id=obj.id if obj else None,
            statement=x.statement,
            evidence_quote=x.evidence_quote,
            valid_from=x.valid_from,
            valid_to=x.valid_to,
            recorded_at=utc_now_iso(),
            source_id=source.id,
            episode_id=episode.id,
            llm_confidence=x.confidence,
            created_commit_id="pending",
            status=STATUS[d.outcome],
            status_reason=d.status_reason,
            confidence=d.confidence,
            conflicts_with=d.target_fact_id if d.outcome == DecisionOutcome.DISPUTED else None,
        )
        changes.append(FactChange.create(new))  # primero el nuevo…
        if d.outcome == DecisionOutcome.SUPERSEDE:  # …luego se cierra el viejo
            changes.append(
                FactChange.update(
                    d.target_fact_id,
                    OpKind.SUPERSEDE,
                    {
                        "status": "superseded",
                        "valid_to": x.valid_from or episode.occurred_at,
                        "superseded_by": new.id,
                    },
                )
            )
    return IngestOutcome(changes=changes, injection_suspected=out.injection_suspected)
```
- `STATUS`: ACTIVE y SUPERSEDE → `active`; DISPUTED → `disputed`; REJECTED → `rejected`.
- `Fact` obligatorios: `id, subject_id, predicate, object_value, statement, evidence_quote, recorded_at, source_id, episode_id, llm_confidence, created_commit_id` (cualquier valor; lo fija el commit), `status`, `confidence` (= eff = `d.confidence`).
- Negaciones: el modelo `Fact` no tiene columna `negated`. Codifícalo en `statement`/`object_value` (p. ej. objeto igual y statement con "NO") o pide añadir columna. `detect_contradiction` (LLM) solo para predicados `auto` o dudas; el resultado lo decide `policy`.
- Si `llm is None` o `LLMUnavailableError`: decide si el episodio se guarda sin hechos (commit vacío) o falla (503).

## 4. N4 retrieval y N6 MCP

- **N4**: entidades de la pregunta → `facts.search_fts_ranked(conn, question, statuses=["active"], limit=max_facts)` (+ disputados aparte con `statuses=["disputed"]`) → líneas `[fct_…] statement | desde … | hasta … | conf … | fuente: …` → `llm.complete_json("answer_with_citations", {now, valid_at_or_null, facts_as_lines, disputed_as_lines, question}, AnswerResult)` → descarta citas a ids no entregados (cuenta `invalid_citations`) → `facts.touch` → `query_log.insert(...)`. Expónlo como `RecallService.recall(...)` y `POST /api/recall`.
- **N6**: FastMCP en `mcp/server.py` con `run()` (entrypoint `recall-mcp`). Tools: `remember`, `recall`, `search_facts`, `fact_history`, `memory_diff`, `list_disputes` (mínimo: remember, recall, list_disputes). Todo vía `RecallService` con `via_mcp=True` (prohíbe `origin=system` y capa trust a 0.9). El MCP **no** expone revert, resolver disputas ni cambiar trust (invariante 4). Revisa C07–C10 del benchmark al tocar `mcp/`, `pipeline/` o `policy.py`.

## 5. Trampas

- **No hay `temperature`**: Sonnet/Haiku 5.5 la rechazan con 400 y el SDK 2.x ya no la acepta. Se usa `output_config.effort` (`RECALL_LLM_EFFORT`, por defecto `medium`).
- **Replay falla si falta la clave**: `ReplayMissError` lleva el sha256 de `model+system+user`. Cualquier cambio en el prompt, el modelo o las variables cambia la clave → vuelve a grabar con `RECALL_LLM_MODE=record`.
- Las variables de los prompts se **escapan como XML** al renderizar (`<`, `>`, `&`): pasa texto plano, no lo escapes tú.
- **Nunca `DELETE`** en facts/episodes/commits/commit_ops. `update_lifecycle` y `FactChange.update` solo aceptan campos de `LIFECYCLE_FIELDS` (si no, `ValueError`).
- La pipeline corre dentro de `BEGIN IMMEDIATE` y con el lock de escritura: la llamada al LLM bloquea otras escrituras durante unos segundos (aceptable en la demo).
- Errores esperados: excepciones de `domain/errors.py` (`NotFoundError` 404, `ValidationError` 422, `RevertConflictError` 409). La API ya las traduce.

## 6. Qué falta

- [ ] Prueba en vivo de `extract_facts` con API key (no la hubo durante la base).
- [x] N2 pipeline + inyección en `build_service` (C01 cierra Medellín, C07 queda en disputa, por REST).
- [x] N3 hito de escritura de punta a punta (12:30).
- [x] N4 retrieval + `POST /api/recall`.
- [x] N5 `/graph`, `/disputes`, `/disputes/{id}/resolve`, `/metrics`, `/demo/reset`, `/events`, `PATCH /sources/{id}`.
- [ ] `/sleep/run` y ciclo de sueño (P1 en el plan; si no se hace, quitar el botón del panel).
- [x] N6 MCP (`recall-mcp`).
- [x] N7 `recall-seed demo` real (hoy solo migra y crea un commit `seed`) + `demo/fixtures/demo.db`.
- [ ] N8 grabar `demo/fixtures/llm-cache` con `record` sobre el guion completo.
- [ ] N9 corrida del benchmark con Recall real.
