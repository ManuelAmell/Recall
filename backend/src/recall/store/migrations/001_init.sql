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

-- Triggers AFTER INSERT para mantener ambos índices (statement y content son inmutables)
CREATE TRIGGER trg_facts_fts_ai AFTER INSERT ON facts BEGIN
  INSERT INTO facts_fts(rowid, statement) VALUES (new.rowid, new.statement);
END;
CREATE TRIGGER trg_summaries_fts_ai AFTER INSERT ON summaries BEGIN
  INSERT INTO summaries_fts(rowid, content) VALUES (new.rowid, new.content);
END;

-- Vocabulario inicial de predicados (seed)
INSERT INTO predicates (name, cardinality, description) VALUES
  ('lives_in',      'one',  'Lugar donde vive (usuario → Bogotá)'),
  ('works_at',      'one',  'Organización donde trabaja (Ana → Acme)'),
  ('manager_is',    'one',  'Jefe directo (Ana → Sofía)'),
  ('leads_project', 'many', 'Proyecto que lidera (Ana → Atlas)'),
  ('deadline_is',   'one',  'Fecha límite (Atlas → 2026-12-15)'),
  ('birthday_is',   'one',  'Cumpleaños (usuario → 05-12)'),
  ('email_is',      'one',  'Correo electrónico (usuario → u@example.com)'),
  ('allergic_to',   'many', 'Alergia (usuario → penicilina)'),
  ('likes',         'many', 'Gustos (usuario → Python)'),
  ('authorizes',    'many', 'Acción autorizada (usuario → acción)');
