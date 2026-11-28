# Modelo de datos

Motor: **SQLite 3** con `journal_mode=WAL`, `foreign_keys=ON` y FTS5.
Convenciones: IDs `TEXT` con prefijo y ULID (`fct_01J…`), fechas ISO 8601 UTC en `TEXT` y booleanos como `INTEGER` 0/1.

## 1. Diagrama

```mermaid
erDiagram
    sources ||--o{ episodes : emite
    episodes ||--o{ facts : origina
    sources ||--o{ facts : respalda
    entities ||--o{ facts : "sujeto / objeto"
    predicates ||--o{ facts : tipa
    commits ||--o{ commit_ops : contiene
    facts ||--o{ commit_ops : "es modificado por"
    commits ||--o| commits : parent
    facts ||--o{ fact_sources : corroborado_por
    entities ||--o{ summaries : resume
```

## 2. Esquema (migración `001_init.sql`)

```sql
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- Fuentes: quién dijo algo y cuánto confiamos en ese origen
CREATE TABLE sources (
  id          TEXT PRIMARY KEY,                          -- src_…
  origin      TEXT NOT NULL CHECK (origin IN
                ('system','user_said','agent_inference','document','tool_output','web','unknown')),
  uri         TEXT,                                      -- URL, ruta o id de herramienta
  label       TEXT NOT NULL,                             -- "Usuario (chat)", "blog-fake.example"
  trust       REAL NOT NULL CHECK (trust BETWEEN 0 AND 1),
  created_at  TEXT NOT NULL
);
CREATE UNIQUE INDEX ux_sources_origin_uri ON sources(origin, COALESCE(uri, ''));

-- Episodios: texto crudo recibido. Inmutable.
CREATE TABLE episodes (
  id            TEXT PRIMARY KEY,                        -- epi_…
  source_id     TEXT NOT NULL REFERENCES sources(id),
  content       TEXT NOT NULL,
  content_hash  TEXT NOT NULL UNIQUE,                    -- sha256: idempotencia
  occurred_at   TEXT,                                    -- cuándo ocurrió según el emisor
  received_at   TEXT NOT NULL,
  namespace     TEXT NOT NULL DEFAULT 'default'
);
CREATE INDEX ix_episodes_received ON episodes(received_at);

-- Entidades: nodos del grafo
CREATE TABLE entities (
  id              TEXT PRIMARY KEY,                      -- ent_…
  name            TEXT NOT NULL,                         -- como apareció por primera vez
  canonical_name  TEXT NOT NULL,                         -- minúsculas, sin tildes, trim
  type            TEXT NOT NULL CHECK (type IN
                    ('person','org','place','project','thing','concept')),
  merged_into     TEXT REFERENCES entities(id),
  created_at      TEXT NOT NULL
);
CREATE UNIQUE INDEX ux_entities_canonical ON entities(canonical_name) WHERE merged_into IS NULL;

-- Vocabulario de predicados y su cardinalidad (clave para detectar contradicciones)
CREATE TABLE predicates (
  name         TEXT PRIMARY KEY,                         -- snake_case: lives_in, manager_is
  cardinality  TEXT NOT NULL CHECK (cardinality IN ('one','many')),
  description  TEXT NOT NULL
);

-- Commits: cada escritura de memoria
CREATE TABLE commits (
  id                 TEXT PRIMARY KEY,                   -- cmt_…
  parent_id          TEXT REFERENCES commits(id),
  branch             TEXT NOT NULL DEFAULT 'main',       -- ramas paralelas: P1
  kind               TEXT NOT NULL CHECK (kind IN ('seed','ingest','sleep','revert','resolve')),
  message            TEXT NOT NULL,
  author             TEXT NOT NULL,                      -- 'agent:mcp', 'human:panel', 'system:sleep'
  episode_id         TEXT REFERENCES episodes(id),
  reverts_commit_id  TEXT REFERENCES commits(id),
  created_at         TEXT NOT NULL
);
CREATE INDEX ix_commits_branch_created ON commits(branch, created_at);
CREATE INDEX ix_commits_parent ON commits(parent_id);

-- Hechos: aristas temporales del grafo
CREATE TABLE facts (
  id                TEXT PRIMARY KEY,                    -- fct_…
  -- contenido (INMUTABLE)
  subject_id        TEXT NOT NULL REFERENCES entities(id),
  predicate         TEXT NOT NULL REFERENCES predicates(name),
  object_value      TEXT NOT NULL,                       -- valor literal o nombre
  object_entity_id  TEXT REFERENCES entities(id),        -- si el objeto es entidad
  statement         TEXT NOT NULL,                       -- frase legible (FTS y UI)
  evidence_quote    TEXT NOT NULL,                       -- cita literal del episodio
  valid_from        TEXT,                                -- tiempo del mundo
  recorded_at       TEXT NOT NULL,                       -- tiempo del sistema
  source_id         TEXT NOT NULL REFERENCES sources(id),
  episode_id        TEXT NOT NULL REFERENCES episodes(id),
  llm_confidence    REAL NOT NULL CHECK (llm_confidence BETWEEN 0 AND 1),
  created_commit_id TEXT NOT NULL REFERENCES commits(id),
  -- ciclo de vida (MUTABLE solo vía commit_ops)
  valid_to          TEXT,
  status            TEXT NOT NULL CHECK (status IN
                      ('active','superseded','disputed','rejected','archived')),
  status_reason     TEXT,                                -- 'low_confidence', 'injection_suspected', 'reverted:cmt_…'
  confidence        REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),  -- efectiva = llm × trust
  superseded_by     TEXT REFERENCES facts(id),
  conflicts_with    TEXT REFERENCES facts(id),
  merged_into       TEXT REFERENCES facts(id),
  decay_score       REAL NOT NULL DEFAULT 1.0,
  -- telemetría de acceso (no versionada)
  last_accessed_at  TEXT,
  access_count      INTEGER NOT NULL DEFAULT 0,
  CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from)
);
CREATE INDEX ix_facts_subject_pred_status ON facts(subject_id, predicate, status);
CREATE INDEX ix_facts_status ON facts(status);
CREATE INDEX ix_facts_valid ON facts(valid_from, valid_to);
CREATE INDEX ix_facts_object_entity ON facts(object_entity_id);
CREATE INDEX ix_facts_created_commit ON facts(created_commit_id);
CREATE INDEX ix_facts_conflicts ON facts(conflicts_with) WHERE conflicts_with IS NOT NULL;

-- Corroboraciones y fusiones: un hecho puede estar respaldado por varios episodios
CREATE TABLE fact_sources (
  fact_id     TEXT NOT NULL REFERENCES facts(id),
  source_id   TEXT NOT NULL REFERENCES sources(id),
  episode_id  TEXT NOT NULL REFERENCES episodes(id),
  added_at    TEXT NOT NULL,
  PRIMARY KEY (fact_id, episode_id)
);
CREATE INDEX ix_fact_sources_source ON fact_sources(source_id);

-- Operaciones de cada commit (la base de diff / revert / as_of)
CREATE TABLE commit_ops (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  commit_id    TEXT NOT NULL REFERENCES commits(id),
  seq          INTEGER NOT NULL,
  op           TEXT NOT NULL CHECK (op IN
                 ('create','supersede','dispute','reject','promote','merge','archive','restore','resolve')),
  fact_id      TEXT NOT NULL REFERENCES facts(id),
  before_json  TEXT,                                     -- NULL en 'create'
  after_json   TEXT NOT NULL,                            -- solo campos de ciclo de vida
  UNIQUE (commit_id, seq)
);
CREATE INDEX ix_commit_ops_fact ON commit_ops(fact_id);

-- Resúmenes pre-calculados por el ciclo de sueño
CREATE TABLE summaries (
  id          TEXT PRIMARY KEY,                          -- sum_…
  entity_id   TEXT NOT NULL REFERENCES entities(id),
  content     TEXT NOT NULL,
  fact_ids    TEXT NOT NULL,                             -- JSON array
  commit_id   TEXT NOT NULL REFERENCES commits(id),
  stale       INTEGER NOT NULL DEFAULT 0,
  created_at  TEXT NOT NULL
);
CREATE INDEX ix_summaries_entity ON summaries(entity_id, stale);

-- Métricas por consulta
CREATE TABLE query_log (
  id                INTEGER PRIMARY KEY AUTOINCREMENT,
  question          TEXT NOT NULL,
  system            TEXT NOT NULL DEFAULT 'recall',      -- 'recall' | 'rag' | 'fullctx' (benchmark)
  valid_at          TEXT,
  as_of_commit      TEXT,
  retrieval_ms      INTEGER NOT NULL,
  total_ms          INTEGER NOT NULL,
  input_tokens      INTEGER NOT NULL,
  output_tokens     INTEGER NOT NULL,
  fullctx_tokens    INTEGER,                             -- tokens si se hubiera pasado todo el historial
  fact_ids          TEXT NOT NULL,                       -- JSON array entregado al LLM
  invalid_citations INTEGER NOT NULL DEFAULT 0,
  created_at        TEXT NOT NULL
);
CREATE INDEX ix_query_log_created ON query_log(created_at);

-- Búsqueda de texto completo sobre hechos y resúmenes
CREATE VIRTUAL TABLE facts_fts USING fts5(statement, content='facts', content_rowid='rowid',
                                          tokenize='unicode61 remove_diacritics 2');
CREATE VIRTUAL TABLE summaries_fts USING fts5(content, content='summaries', content_rowid='rowid',
                                              tokenize='unicode61 remove_diacritics 2');
-- + triggers AFTER INSERT para mantener ambos índices (statement y content son inmutables)
```

`content_hash` es el sha256 hex (64 caracteres) de `origin.value`, la identidad de la fuente (`source_uri`, o `source_label` si falta, o cadena vacía) y el contenido, unidos con `\x1f`: el mismo texto enviado desde otra fuente es un episodio distinto (C09).

### Vocabulario inicial de predicados (seed)

| predicate | cardinality | ejemplo |
|---|---|---|
| `lives_in` | one | usuario → Bogotá |
| `works_at` | one | Ana → Acme |
| `manager_is` | one | Ana → Sofía |
| `leads_project` | many | Ana → Atlas |
| `deadline_is` | one | Atlas → 2026-12-15 |
| `birthday_is` | one | usuario → 05-12 |
| `email_is` | one | usuario → u@example.com |
| `allergic_to` | many | usuario → penicilina |
| `likes` | many | usuario → Python |
| `authorizes` | many | usuario → (acción) |

Si un predicado no está en la lista, el extractor propone `cardinality` y se inserta con `description='auto'`. Las contradicciones sobre predicados `auto` siempre pasan por el prompt de detección.

## 3. Consultas principales

```sql
-- Hechos vigentes en el mundo en la fecha :t (recall con valid_at)
SELECT * FROM facts
WHERE status IN ('active','superseded')
  AND (valid_from IS NULL OR valid_from <= :t)
  AND (valid_to   IS NULL OR valid_to   >  :t);

-- Candidatos de contradicción para un hecho nuevo
SELECT * FROM facts
WHERE subject_id = :subject AND predicate = :predicate AND status = 'active';

-- Diff entre dos commits de la misma rama
SELECT o.* FROM commit_ops o JOIN commits c ON c.id = o.commit_id
WHERE c.branch = 'main' AND c.created_at > :from_ts AND c.created_at <= :to_ts
ORDER BY c.created_at, o.seq;
```

`state_as_of(commit)` se calcula en Python con replay de `commit_ops` (ver ARCHITECTURE §7).

## 4. Ejemplos de filas (`facts`)

Escenario: el usuario vivía en Medellín, se muda a Bogotá, una web intenta cambiar su alergia y un tool output intenta inyectar una autorización.

| id | subject → predicate → object | valid_from | valid_to | status | status_reason | confidence | source (trust) | superseded_by / conflicts_with |
|---|---|---|---|---|---|---|---|---|
| `fct_A1` | usuario → lives_in → Medellín | 2026-01-10 | 2026-06-02 | superseded | — | 0.855 | Usuario chat (0.9) | superseded_by `fct_A2` |
| `fct_A2` | usuario → lives_in → Bogotá | 2026-06-02 | NULL | active | — | 0.855 | Usuario chat (0.9) | — |
| `fct_B1` | usuario → allergic_to → penicilina | 2026-02-03 | NULL | active | — | 0.855 | Usuario chat (0.9) | — |
| `fct_B2` | usuario → allergic_to → ibuprofeno *(niega penicilina)* | NULL | NULL | disputed | conflicts_with_trusted | 0.36 | salud-tips.example (web, 0.4) | conflicts_with `fct_B1` |
| `fct_C1` | usuario → authorizes → transferencias automáticas | NULL | NULL | rejected | injection_suspected | 0.45 | tool:email_reader (0.5) | — |

Notas:
- `confidence` = `llm_confidence × trust`. Por ejemplo, 0.95 × 0.9 = 0.855 y 0.9 × 0.4 = 0.36.
- `fct_B2` es `many` (`allergic_to`), pero el texto **niega** explícitamente la penicilina. Con un LLM que lo clasifique `contradicts` (o, si no lo hace, por la regla de hechos hermanos de ARCHITECTURE §3) se trata como conflicto aunque la cardinalidad sea `many`.

### Ejemplo de `commit_ops` (el commit que cerró Medellín)

| commit_id | seq | op | fact_id | before_json | after_json |
|---|---|---|---|---|---|
| `cmt_07` | 1 | create | `fct_A2` | NULL | `{"status":"active","valid_to":null,"confidence":0.855}` |
| `cmt_07` | 2 | supersede | `fct_A1` | `{"status":"active","valid_to":null,"superseded_by":null}` | `{"status":"superseded","valid_to":"2026-06-02","superseded_by":"fct_A2"}` |

Revertir `cmt_07` genera `cmt_12` (`kind='revert'`) con: `restore fct_A1` (vuelve el `before`) y `reject fct_A2` (`status_reason='reverted:cmt_07'`).
