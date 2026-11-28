# CLAUDE.md

Instrucciones para Claude Code en este repo. Las reglas generales (mapa, comandos, invariantes y convenciones) están en AGENTS.md y se importan aquí:

@AGENTS.md

## Específico de Claude Code

- **Idioma**: documentación, mensajes de commit y textos de la UI en español. Identificadores de código en inglés.
- **Documentación de librerías**: antes de escribir código contra FastAPI, el SDK de MCP para Python (`mcp` / FastMCP), el SDK `anthropic`, Pydantic, react-force-graph o Vite, consulta la documentación actual con Context7. No asumas APIs de memoria.
- **Modelos**: `claude-sonnet-5-5` (extracción, contradicciones, respuesta, juez del benchmark) y `claude-haiku-5-5` (resúmenes del ciclo de sueño). Configurables con `RECALL_MODEL_MAIN` y `RECALL_MODEL_FAST`. No los hardcodees fuera de `llm/config.py`.
- **Commits**: no hagas `git commit` ni `git push` salvo petición explícita.
- **Antes de declarar algo terminado**: ejecuta `uv run pytest` y `uv run ruff check .` (y `npm run build` si tocaste `frontend/`) y muestra el resultado real.
- **Plan antes de ejecutar**: para cambios que toquen más de una carpeta de `backend/src/recall/`, propón el plan primero.
- **Tiempo**: es un hackatón con 3 h 20 min de desarrollo (ver [docs/00-reglas-hackathon.md](docs/00-reglas-hackathon.md)). El código se escribe solo dentro del tiempo oficial (regla 6.1.6). Si una tarea no cabe en su franja del [plan de trabajo](docs/05-plan-de-trabajo.md), dilo y propón el recorte en lugar de extenderla.
- **Prompts**: se editan en `backend/src/recall/prompts/*.md`. Si cambias el esquema JSON de salida, actualiza el modelo Pydantic correspondiente en `llm/schemas.py`, los fixtures de replay y [docs/04-prompts.md](docs/04-prompts.md) en el mismo cambio.
- **Seguridad**: cualquier cambio en `mcp/`, `pipeline/` o `domain/policy.py` requiere revisar los casos C07–C10 del benchmark (envenenamiento y su falso positivo) antes de darlo por bueno.
