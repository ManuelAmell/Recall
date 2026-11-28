# backend

Núcleo de Recall en Python 3.12: API REST (FastAPI), servidor MCP (FastMCP) y worker del ciclo de sueño, en un solo proceso.

```
src/recall/
├── domain/       modelos Pydantic, errores, policy.py (puro, sin I/O)
├── store/        SQLite: migraciones (migrations/001_init.sql), repositorios, FTS5
├── versioning/   commit, diff, revert, state_as_of
├── pipeline/     ingesta: extract → entities → contradictions → policy → commit
├── retrieval/    búsqueda + respuesta con citas + query_log
├── sleep/        dedup, decay, promoción, resúmenes
├── llm/          gateway (live | record | replay | ollama), schemas.py, config.py
├── prompts/      prompts .md (fuente de verdad)
├── api/          FastAPI: routers del panel y operaciones de humanos
└── mcp/          servidor MCP: remember, recall, search_facts, fact_history, memory_diff, list_disputes
tests/
├── unit/         domain, versioning, policy (casos C07–C10)
├── integration/  pipeline + store con LLM en replay
└── fixtures/     respuestas LLM grabadas y episodios de prueba
```

Scripts objetivo de `pyproject.toml`: `recall-api`, `recall-mcp` y `recall-seed`.
Dependencias previstas: `fastapi`, `uvicorn`, `pydantic`, `mcp`, `anthropic`, `httpx`, `rapidfuzz`, `python-ulid`; para desarrollo, `pytest`, `pytest-cov`, `pytest-asyncio` y `ruff`.
Consulta la documentación actual (Context7) antes de fijar versiones y APIs.

Comandos: ver [AGENTS.md](../AGENTS.md#comandos).

## Proveedor LLM

En el `.env` de la raíz, configura `RECALL_LLM_PROVIDER=gemini` y
`GEMINI_API_KEY` para usar Google Gemini. El modelo por defecto es
`gemini-3.5-flash-lite` (en el plan gratuito `gemini-3.8-flash` solo admite 20
peticiones al día). Para Anthropic, usa `RECALL_LLM_PROVIDER=anthropic` con
`ANTHROPIC_API_KEY`.

Los modelos se configuran por proveedor: `RECALL_MODEL_MAIN`/`RECALL_MODEL_FAST`
para Anthropic y `RECALL_GEMINI_MODEL_MAIN`/`RECALL_GEMINI_MODEL_FAST` para Gemini
(una `.env` con nombres `claude-*` no afecta a Gemini). `RECALL_GEMINI_THINKING_LEVEL`
(por defecto `low`; vacío = el del modelo) controla el razonamiento de Gemini 3. Los modos `live`, `record` y `replay` se seleccionan con
`RECALL_LLM_MODE`. Para reproducir la caché, usa los mismos modelos con los
que se grabó.
