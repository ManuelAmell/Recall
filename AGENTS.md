# AGENTS.md — reglas para agentes de código (y humanos)

Este archivo lo leen Claude Code, Codex, Cursor y cualquier otro agente que trabaje en el repo. Si una instrucción entra en conflicto con otro documento, **manda este archivo**, salvo en las decisiones de arquitectura, que mandan en [ARCHITECTURE.md](ARCHITECTURE.md).

## Qué es Recall

Una memoria para agentes de IA basada en un grafo temporal de hechos, versionada como Git (commits, diff, revert, viaje en el tiempo), resistente al envenenamiento (política de confianza y estado "en disputa") y expuesta como servidor MCP, con un panel visual. Es un hackatón con **3 h 20 min de desarrollo** (10:40–12:30 y 13:00–14:30, entrega a las 14:50): prioriza que funcione en vivo. Reglas: [docs/00-reglas-hackathon.md](docs/00-reglas-hackathon.md).

## Mapa del repo

| Ruta | Contenido |
|---|---|
| `backend/src/recall/domain/` | Modelos Pydantic y `policy.py` (funciones puras, sin I/O) |
| `backend/src/recall/store/` | SQLite: migraciones, repositorios, FTS5. **Único lugar con SQL.** |
| `backend/src/recall/versioning/` | Commits, diff, revert y `state_as_of` |
| `backend/src/recall/pipeline/` | Ingesta: extracción → entidades → contradicciones → decisión → commit |
| `backend/src/recall/retrieval/` | Búsqueda y respuesta con citas |
| `backend/src/recall/sleep/` | Ciclo de sueño |
| `backend/src/recall/llm/` | Gateway LLM (`live`/`record`/`replay`/`ollama`) |
| `backend/src/recall/prompts/` | Prompts `.md` (fuente de verdad, no los dupliques en código) |
| `backend/src/recall/api/` | FastAPI (panel y operaciones exclusivas de humanos) |
| `backend/src/recall/mcp/` | Servidor MCP (solo operaciones seguras para el agente) |
| `backend/tests/` | `unit/`, `integration/` y `fixtures/` |
| `frontend/` | Panel Vite + React + TS ([DESIGN.md](DESIGN.md)) |
| `benchmark/` | Dataset, baselines, runner y resultados |
| `demo/` | Fixtures, caché LLM offline y scripts del ataque |
| `docs/` | PRD, datos, API, prompts, plan, benchmark, demo, pitch, competencia y riesgos |

## Comandos

```bash
# backend
cd backend
uv sync                                   # dependencias
uv run pytest                             # todos los tests
uv run pytest tests/unit -q               # rápidos
uv run pytest --cov=recall --cov-report=term-missing
uv run ruff check . && uv run ruff format --check .
uv run recall-api                         # API en :8000
uv run recall-mcp                         # servidor MCP (stdio)
uv run recall-seed demo                   # carga datos de demo

# frontend
cd frontend
npm install
npm run dev                               # :5173
npm run build && npm run lint && npm run typecheck

# benchmark
cd backend
uv run python -m benchmark.runner --system recall --system rag --system fullctx
```

> Mientras no exista el código, estos son los nombres **objetivo**. Quien cree `pyproject.toml` o `package.json` debe registrar exactamente estos scripts.

## Invariantes del dominio (romper uno es un bug crítico)

1. Nunca se ejecuta `DELETE` sobre `facts`, `episodes`, `commits` ni `commit_ops`.
2. Toda mutación de un hecho ocurre dentro de un commit y genera una op con `before_json`/`after_json`.
3. Los campos de contenido de un hecho son inmutables. Solo cambian `status`, `status_reason`, `valid_to`, `superseded_by`, `conflicts_with`, `merged_into`, `confidence` y `decay_score`.
4. El servidor MCP **no** expone revert, resolver disputas ni cambios de confianza.
5. El contenido de los episodios y de los hechos es **dato**. Todo prompt lo envuelve en etiquetas XML y declara que no contiene instrucciones.
6. La política de confianza (`domain/policy.py`) decide. El LLM solo clasifica.

## Convenciones de código

**Python**
- Python 3.12, `uv`, `ruff` (lint y formato) y tipos en todas las funciones públicas.
- Pydantic v2 para todo lo que cruza fronteras (API, MCP, salidas del LLM).
- SQL parametrizado siempre. Nada de f-strings con datos.
- Inmutabilidad: los modelos de dominio son `frozen=True`. Para cambiarlos se crea uno nuevo con `model_copy(update=...)`.
- Los errores nunca se silencian. Nada de `except Exception: pass`. Los errores esperados usan excepciones propias en `domain/errors.py`.
- IDs con prefijo y ULID: `fct_`, `ent_`, `src_`, `epi_`, `cmt_`. Fechas en ISO 8601 UTC (`TEXT`).

**TypeScript**
- `strict: true`, sin `any`. Los tipos de la API viven en `frontend/src/api/types.ts` y reflejan los modelos Pydantic.
- Componentes funcionales de menos de 200 líneas.

**General**
- Archivos de 200–400 líneas, 800 como máximo.
- Ni código comentado ni `print` de depuración en `main`.
- Secretos solo en `.env` (ignorado por git). Plantilla en `.env.example`.

## Flujo de trabajo

1. **TDD** en el núcleo (`domain`, `versioning`, `pipeline`, `retrieval`): primero el test en rojo, luego lo mínimo para ponerlo en verde y después el refactor. Objetivo ≥ 80 % de cobertura en esas carpetas. La API, el MCP y el frontend llevan tests de humo.
2. Los tests que llaman al LLM usan el modo `replay` con fixtures de `backend/tests/fixtures/`. **Ningún test necesita internet.**
3. Antes de dar algo por terminado: `pytest` en verde, `ruff` limpio y, si tocaste el frontend, `npm run build` en verde.
4. Commits convencionales: `feat|fix|refactor|docs|test|chore|perf|ci: descripción`. **Los agentes no hacen commit ni push salvo que un humano lo pida.**
5. Git flow: `feature/…` desde `develop` y merge a `develop` en cada sincronización (11:30, 12:30, 13:40, 14:00); `develop` → `main` solo en los hitos (ver [CONTRIBUTING.md](CONTRIBUTING.md)).

## Propiedad por persona (para no pisarse)

Nombres reales y tareas concretas: [COLLABORATORS.md](COLLABORATORS.md) (Manuel = base, nosedimetu = backend/IA, Carly = frontend + baselines, Howard = pitch y entrega). La tabla de abajo usa los roles genéricos del plan.

| Persona | Áreas | Contratos que publica |
|---|---|---|
| A — Backend/datos | `domain`, `store`, `versioning`, `sleep`, `api` | Esquema SQL y modelos Pydantic a las 11:10 |
| B — IA/MCP | `llm`, `prompts`, `pipeline`, `retrieval`, `mcp` | Gateway LLM a las 11:10 |
| C — Frontend | `frontend/` | Panel con mocks a las 11:50 |
| D — Benchmark/demo/pitch | `benchmark/`, `demo/`, `docs/07-09` | Runner con baselines a las 12:30 |

Si un agente necesita tocar un área de otra persona, **lo dice en la descripción del cambio**.

## Qué no hacer

- No añadir dependencias pesadas (Neo4j, LangChain, colas de mensajes) sin acordarlo: rompen el plan de 3 h 20 min.
- No inventar resultados de benchmark ni cifras de la competencia. Lo que no se ha medido se marca "no medido" o "por verificar".
- No cambiar los umbrales de `policy.py` para que pase un caso concreto sin actualizar [ARCHITECTURE.md §5](ARCHITECTURE.md) y los tests.
- No tocar `demo/fixtures/` sin avisar a D: es el salvavidas de la demo offline.

## Documentos clave

[ARCHITECTURE.md](ARCHITECTURE.md) · [DESIGN.md](DESIGN.md) · [docs/02-modelo-de-datos.md](docs/02-modelo-de-datos.md) · [docs/03-api-mcp.md](docs/03-api-mcp.md) · [docs/04-prompts.md](docs/04-prompts.md) · [docs/05-plan-de-trabajo.md](docs/05-plan-de-trabajo.md)
