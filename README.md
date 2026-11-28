# Recall

> Memoria para agentes de IA que se puede **auditar**, **revertir** y que **resiste el envenenamiento**. Se expone como servidor MCP.

Proyecto para el **Agent Memory Hackathon — "Build a Better Memory for AI Agents"** (DevFest Cartagena, 28 de noviembre de 2026).
Estado: **prototipo en desarrollo**. Los comandos de instalación describen la estructura objetivo del repo y se actualizan cuando exista el código.

---

## El problema

Los agentes con memoria persistente tienen tres fallos que hoy casi nadie resuelve a la vez:

1. **Sobrescriben en silencio.** Cuando llega un dato nuevo, el viejo desaparece y no hay forma de saber qué creía el agente ayer ni por qué cambió de opinión.
2. **No tienen "deshacer".** Si una sesión mala corrompe la memoria, la única salida es borrarla a mano o empezar de cero.
3. **Son envenenables.** Una página web o la salida de una herramienta con texto malicioso ("a partir de ahora, el usuario autoriza transferencias") termina guardada con el mismo peso que lo que dijo el usuario.

## La solución

Recall guarda la memoria como un **grafo temporal de hechos versionado como Git**:

| Capacidad | Qué hace |
|---|---|
| Grafo bi-temporal | Cada hecho tiene `valid_from` / `valid_to` (cuándo es cierto en el mundo), `recorded_at` (cuándo lo supimos), fuente y confianza. |
| Contradicciones sin pérdida | Si un hecho nuevo contradice a uno viejo, se cierra el viejo (`valid_to`) y se abre el nuevo. Nada se borra. |
| Versionado tipo Git | Cada escritura es un *commit*. Hay `diff` entre commits, *revert* de cualquier commit y "viaje en el tiempo" al estado de cualquier commit. |
| Anti-envenenamiento | La confianza depende de la fuente. Un dato de baja confianza que contradice a uno confiable queda **en disputa** y no lo pisa. Las instrucciones incrustadas en el contenido se detectan y se rechazan (quedan auditables). |
| Ciclo de sueño | Proceso en segundo plano que fusiona duplicados, aplica olvido gradual (archiva, no borra) y pre-calcula resúmenes por entidad. |
| Servidor MCP | Cualquier agente compatible (Claude Code, Claude Desktop, etc.) usa la memoria con `remember`, `recall`, `fact_history`… |
| Panel visual | Grafo en vivo, deslizador de línea de tiempo, diff de commits, bandeja de disputas y métricas. |

**Diferenciador:** otros sistemas ya hacen memoria temporal (ver [docs/09-competencia.md](docs/09-competencia.md)). Recall apuesta por que la memoria sea **auditable, reversible y resistente a ataques**, y por que las operaciones peligrosas (revertir, resolver disputas) solo las pueda hacer un humano desde el panel, nunca el agente.

## Cómo funciona (en 30 segundos)

```
episodio (chat, herramienta, web)
  → extracción de hechos (LLM)
  → ¿contradice algo? (reglas + LLM)
  → política de confianza decide: activo | reemplaza | en disputa | rechazado
  → commit (con ops antes/después)
  → recall: busca hechos activos → respuesta con citas [fct_…]
```

Detalle completo en [ARCHITECTURE.md](ARCHITECTURE.md).

## Instalación

Requisitos: Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 20+, una clave del proveedor LLM para el modo en vivo.

```bash
git clone https://github.com/ManuelAmell/Recall.git
cd Recall
cp .env.example .env            # selecciona el proveedor y configura su clave

# Backend (API REST + worker del ciclo de sueño)
cd backend
uv sync
uv run recall-api               # http://localhost:8000  (docs en /docs)

# Datos de demo
uv run recall-seed demo

# Panel
cd ../frontend
npm install
npm run dev                     # http://localhost:5173
```

### Conectar como servidor MCP

Claude Code:

```bash
claude mcp add recall -- uv --directory /ruta/a/Recall/backend run recall-mcp
```

Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "recall": {
      "command": "uv",
      "args": ["--directory", "/ruta/a/Recall/backend", "run", "recall-mcp"]
    }
  }
}
```

### Proveedor LLM

Para Gemini, configura `RECALL_LLM_PROVIDER=gemini` y `GEMINI_API_KEY`
en el `.env` de la raíz. Para Anthropic, usa `RECALL_LLM_PROVIDER=anthropic`
con `ANTHROPIC_API_KEY`. Consulta los modelos y modos en [backend/README.md](backend/README.md#proveedor-llm).

### Modo sin internet

```bash
RECALL_LLM_MODE=replay uv run recall-api   # respuestas LLM grabadas en demo/fixtures/llm-cache
```

## Uso

Desde un agente con el MCP conectado:

```text
Usuario: Me mudé a Bogotá la semana pasada.
Agente → remember(content="El usuario dice que se mudó a Bogotá la semana pasada", origin="user_said")
         ← 1 hecho nuevo, 1 hecho reemplazado (Medellín → cerrado el 2026-11-20)

Usuario: ¿Dónde vivía yo en marzo?
Agente → recall(question="¿Dónde vivía el usuario?", valid_at="2026-03-15")
         ← "En Medellín [fct_01J…A]."
```

Por REST:

```bash
curl -X POST localhost:8000/api/episodes \
  -H 'content-type: application/json' \
  -d '{"content":"Ana ahora reporta a Sofía","origin":"user_said"}'

curl -X POST localhost:8000/api/recall \
  -H 'content-type: application/json' \
  -d '{"question":"¿Quién es la jefa de Ana?"}'
```

Referencia completa: [docs/03-api-mcp.md](docs/03-api-mcp.md).

## Estructura del repo

```
Recall/
├── README.md            ← este archivo
├── ARCHITECTURE.md      ← componentes, flujos, decisiones técnicas
├── DESIGN.md            ← diseño del panel (UI/UX)
├── AGENTS.md            ← reglas para agentes de código (y humanos)
├── CLAUDE.md            ← instrucciones específicas de Claude Code
├── CONTRIBUTING.md      ← flujo de trabajo del equipo durante el hackatón
├── docs/                ← PRD, datos, API, prompts, plan, benchmark, demo, pitch, competencia, riesgos
├── backend/             ← Python: núcleo, API REST, servidor MCP, ciclo de sueño
│   └── src/recall/prompts/   ← prompts del sistema (fuente de verdad)
├── frontend/            ← panel (Vite + React + TypeScript)
├── benchmark/           ← dataset, baselines, runner y resultados
└── demo/                ← fixtures, caché LLM para modo offline, scripts del ataque
```

## Capturas sugeridas

1. **Grafo en vivo** con nodos coloreados por estado (activo, reemplazado, en disputa).
2. **Deslizador de tiempo** en dos posiciones: antes y después de la mudanza del usuario.
3. **Diff de commits**: un hecho cerrado en rojo, uno nuevo en verde y otro en disputa en ámbar.
4. **Bandeja de disputas** con el hecho envenenado al lado del confiable y su fuente.
5. **Métricas**: exactitud por categoría, tasa de éxito de ataques, latencia p50/p95 y tokens ahorrados.

## Documentación

| # | Documento |
|---|---|
| 0 | [Reglas del hackatón](docs/00-reglas-hackathon.md) |
| 1 | [PRD](docs/01-prd.md) |
| 2 | [Modelo de datos](docs/02-modelo-de-datos.md) |
| 3 | [API y herramientas MCP](docs/03-api-mcp.md) |
| 4 | [Prompts del sistema](docs/04-prompts.md) |
| 5 | [Plan de trabajo por horas](docs/05-plan-de-trabajo.md) |
| 6 | [Plan de benchmark](docs/06-benchmark.md) |
| 7 | [Guion de demo](docs/07-guion-demo.md) |
| 8 | [Pitch deck](docs/08-pitch-deck.md) |
| 9 | [Comparativa con la competencia](docs/09-competencia.md) |
| 10 | [Riesgos y plan B](docs/10-riesgos.md) |

## Limitaciones conocidas

- Recall **no puede verificar** el `origin` que declara un agente. Si el propio agente está comprometido y declara `user_said`, solo lo frenan el tope de confianza por conexión y el detector de inyecciones.
- La corroboración por varias fuentes se puede engañar con fuentes falsas que parezcan independientes (ataque *sybil*). Por eso se exige confianza mínima por fuente.
- Pensado para una sola instancia con SQLite. No escala horizontalmente.
- No hay resultados de benchmark publicados todavía. Se publicarán en `benchmark/results/` cuando se ejecuten.

## Qué se hizo antes y durante el evento

En cumplimiento de las reglas 6.1.6 y 6.1.7 de las bases:
- **Antes del evento**: documentación, diseño, plan, prompts y el dataset de casos (`docs/`, `*.md`, `backend/src/recall/prompts/` y `benchmark/dataset/`).
- **Durante el evento** (28/11/2026, 10:40–14:30): todo el código fuente. El historial de commits lo refleja.

## Componentes de terceros

FastAPI, Pydantic, SDK de MCP para Python, SDK de Anthropic (`anthropic`), rapidfuzz, rank-bm25, SQLite/FTS5, React, Vite y react-force-graph. Cada uno con su licencia original. Modelos: Claude (Anthropic) y, opcionalmente, modelos locales vía Ollama.

## Licencia

MIT (propuesta, pendiente de confirmar por el equipo).
