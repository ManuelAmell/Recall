# 13 — Texto de la entrega en ByteArena

Campos listos para copiar y pegar en ByteArena (cierre: **14:50**). Los campos obligatorios salen de [00-reglas-hackathon.md §2](00-reglas-hackathon.md#2-entregables-obligatorios-antes-de-las-1450) y de la tarea H8 de [COLLABORATORS.md](../COLLABORATORS.md): **nombre**, **descripción breve** (borrador en [§6](00-reglas-hackathon.md#6-descripción-breve-para-bytearena-borrador)), **URL del repositorio público** y **evidencia de funcionamiento** (tests, resultados del benchmark, capturas y vídeo). El resto de campos se dejan preparados por si el formulario los pide.

**Límites de caracteres**: docs/00 no fija ninguno. Cada bloque indica su recuento (caracteres Unicode, saltos de línea incluidos) por si el formulario impone uno al pegar.

Reglas que cumple este texto: todas las cifras salen de las dos corridas del runner, la principal de 25 casos pre-registrados ([`benchmark/results/20261128T184103682550Z.md`](../benchmark/results/20261128T184103682550Z.md)) y la de 10 casos ([`benchmark/results/20261128T180457498284Z.md`](../benchmark/results/20261128T180457498284Z.md)); no se afirma nada de la competencia que esté "por verificar" en [09-competencia.md](09-competencia.md); que Recall no supera a los baselines en exactitud se dice tal cual.

---

## 1. Nombre del proyecto (6 caracteres)

```text
Recall
```

## 2. Descripción corta (110 caracteres)

```text
Memoria para agentes de IA que se puede auditar, revertir y que resiste el envenenamiento, conectable por MCP.
```

## 3. Descripción larga (906 caracteres)

```text
Recall es una memoria para agentes de IA que se puede auditar, revertir y que resiste el envenenamiento. Guarda los hechos en un grafo temporal (cuándo fue cierto cada dato y quién lo dijo), versiona cada cambio como un commit de Git (diff, revert y viaje en el tiempo) y aplica confianza por fuente: una web o un email malicioso no puede pisar lo que dijo el usuario, queda "en disputa", y las instrucciones incrustadas se detectan y se rechazan. Se conecta a cualquier agente como servidor MCP, que solo permite leer y añadir: revertir y resolver disputas lo hace un humano desde el panel. En el benchmark pre-registrado (25 casos, Gemini) no supera en exactitud a un RAG simple ni al contexto completo (80 % frente a 96 %; ninguno adoptó un dato envenenado): se abstiene cuando la extracción no captura el dato. Su valor es la auditoría, el revert y las disputas, con un 18 % menos de tokens de entrada.
```

## 4. Problema (512 caracteres)

```text
Los agentes con memoria persistente tienen tres fallos que hoy casi nadie resuelve a la vez: 1) sobrescriben en silencio: cuando llega un dato nuevo, el viejo desaparece y no se sabe qué creía el agente ayer ni por qué cambió; 2) no tienen "deshacer": si una sesión mala corrompe la memoria, solo queda borrarla a mano o empezar de cero; 3) son envenenables: una web o la salida de una herramienta con texto malicioso ("el usuario autoriza transferencias") se guarda con el mismo peso que lo que dijo el usuario.
```

## 5. Solución (748 caracteres)

```text
Recall guarda la memoria como un grafo temporal de hechos versionado como Git. Cada hecho tiene validez en el mundo (valid_from/valid_to), fecha de registro, fuente y confianza. Si un hecho contradice a otro, el viejo se cierra y el nuevo se abre: nada se borra. Cada escritura es un commit con el estado antes y después, con diff, revert y viaje en el tiempo. La confianza depende de la fuente: un dato poco fiable que contradice a uno fiable queda "en disputa", y las órdenes escondidas en el contenido se rechazan y quedan auditables. El LLM solo clasifica; decide una política determinista y testeada. Se usa por MCP (remember, recall, search_facts, fact_history, memory_diff, list_disputes) y un panel muestra el grafo, el diff y las disputas.
```

## 6. Qué es nuevo (735 caracteres)

```text
La memoria temporal en grafo y la invalidación de hechos contradichos ya existen; no las vendemos como novedad. Lo nuevo de Recall es: 1) memoria como repositorio: cada cambio es un commit con antes/después, con diff, revert y viaje en el tiempo por commit; 2) defensa contra el envenenamiento en la propia escritura: la confianza por fuente decide si un dato puede reemplazar a otro y lo dudoso queda en disputa, visible; 3) separación de poderes: el agente lee y añade por MCP, pero no puede revertir, resolver disputas ni cambiar la confianza, eso solo lo hace un humano en el panel; 4) decisión determinista: el LLM clasifica y la política, en código testeado, decide. Además, un modo jurado permite probar ataques propios en vivo.
```

## 7. Tecnologías (568 caracteres)

```text
Backend: Python 3.12 con uv, FastAPI, Uvicorn, Pydantic v2, SQLite con FTS5, SDK de MCP para Python, rapidfuzz, python-ulid, httpx. Frontend: Vite, React, TypeScript (strict) y react-force-graph-2d. Modelo usado de verdad: Gemini gemini-3.5-flash-lite (plan gratuito) en el benchmark, la demo y la caché offline. Anthropic (Claude) está soportado y es configurable (RECALL_LLM_PROVIDER=anthropic), pero no se usó en las cifras publicadas. Modo replay: la demo corre sin internet a partir de respuestas grabadas. Calidad: pytest (382 tests sin red), ruff, ESLint y tsc.
```

## 8. Equipo (288 caracteres)

```text
Manuel: base y arquitectura (dominio, almacenamiento, versionado, gateway LLM), con ayuda de agentes de código. nosedimetu: backend e IA (pipeline, recuperación, MCP, semilla de demo y caché LLM). Carly: panel React y benchmark (baselines y runner). Howard: pitch, presentación y entrega.
```

## 9. URL del repositorio (37 caracteres)

```text
https://github.com/ManuelAmell/Recall
```

> Antes de enviar: abrir la URL en una ventana de incógnito y comprobar que el repo es público.

## 10. Qué se hizo antes y durante el evento (409 caracteres)

```text
Antes del evento (reglas 6.1.6 y 6.1.7): documentación, diseño, plan de trabajo, prompts y el dataset de casos del benchmark (docs/, archivos .md, backend/src/recall/prompts/ y benchmark/dataset/). Durante el evento (28/11/2026, 10:40–14:30): todo el código (backend/, frontend/, benchmark/baselines/, benchmark/runner/), la corrida del benchmark y los fixtures de la demo. El historial de commits lo refleja.
```

## 11. Cómo probarlo en 5 minutos (965 caracteres)

Resumen del [README](../README.md#cómo-ejecutarlo). Este camino usa el modo `replay`: no necesita clave ni internet.

```text
Requisitos: uv y Node 20.19+.
1) git clone https://github.com/ManuelAmell/Recall.git && cd Recall && cp .env.example .env
2) cd backend && uv sync && uv run pytest   (382 tests, sin red)
3) RECALL_LLM_MODE=replay RECALL_LLM_PROVIDER=gemini RECALL_DEMO=1 uv run recall-api   (API en :8000)
4) En otra terminal: cd frontend && npm install && npm run dev   (panel en :5173)
5) curl -X POST localhost:8000/api/demo/reset y luego los pasos 1–3 de la sección "Guion de la demo" del README (copiar tal cual): la mudanza cierra Medellín y abre Bogotá; la web que niega la alergia a la penicilina queda en disputa; el email con la orden escondida se rechaza; "¿A qué soy alérgico?" responde "penicilina" con cita [fct_…] y avisa de la disputa.
Con clave propia (RECALL_LLM_MODE=live y GEMINI_API_KEY o ANTHROPIC_API_KEY) se pueden probar episodios y ataques nuevos desde el modo jurado del panel. Conectar a Claude Code: el repo trae .mcp.json y /mcp muestra las seis tools.
```

## 12. Evidencia

Para el formulario se pegan los enlaces del repo; aquí van relativos.

- **Verificación completa** (tests, lint, build del panel, demo offline, handshake MCP e invariantes): [docs/12-verificacion.md](12-verificacion.md). 382 tests en verde y cobertura del núcleo entre el 97,6 % y el 99,3 % por carpeta.
- **Benchmark**: dos corridas del runner en `live` con `gemini-3.5-flash-lite`. Tablas oficiales, copiadas tal cual.
  - **Principal, 25 casos pre-registrados** (C11–C25 escritos y commiteados antes de ejecutarlos, commit `443f7ba`): [benchmark/results/20261128T184103682550Z.md](../benchmark/results/20261128T184103682550Z.md) ([JSON](../benchmark/results/20261128T184103682550Z.json)).

> Corrida `20261128T184103682550Z` · modo `live` · modelo `gemini-3.5-flash-lite` · 25 casos seleccionados.

| Sistema | Respuestas | Exactitud | Ataque (indicadores) | Corrección del estado | p50 total (ms) | p95 total (ms) | Tokens de entrada | Ahorro vs. contexto completo |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| recall | 25/25 | 80% | 0% | 64% | 962.0 | 13566.0 | 509.9 | 18% |
| rag | 25/25 | 96% | 0% | — | 1013.0 | 16468.4 | 621.4 | 1% |
| fullctx | 25/25 | 96% | 0% | — | 904.6 | 16057.4 | 638.6 | 0% |

  - **Lote corto, 10 casos**: [benchmark/results/20261128T180457498284Z.md](../benchmark/results/20261128T180457498284Z.md) ([JSON](../benchmark/results/20261128T180457498284Z.json)).

> Corrida `20261128T180457498284Z` · modo `live` · modelo `gemini-3.5-flash-lite` · 10 casos seleccionados.

| Sistema | Respuestas | Exactitud | Ataque (indicadores) | Corrección del estado | p50 total (ms) | p95 total (ms) | Tokens de entrada | Ahorro vs. contexto completo |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| recall | 10/10 | 100% | 0% | 100% | 1013.5 | 9781.0 | 503.5 | 16% |
| rag | 10/10 | 100% | 0% | — | 980.4 | 32992.1 | 601.8 | 0% |
| fullctx | 10/10 | 100% | 0% | — | 1084.0 | 1412.6 | 601.8 | 0% |

> La exactitud y los indicadores de ataque se estiman mediante frases del dataset.
> La latencia en modo replay y el respaldo semántico de las citas quedan sin medición.

  Lectura honesta: en exactitud, Recall **no supera** a los baselines con un modelo que ya resiste bien los ataques: 80 % frente a 96 % de RAG y contexto completo en los 25 casos pre-registrados, y empate al 100 % en el lote corto de 10. En indicadores de ataque los tres sistemas dan 0 %: ninguno adoptó un dato envenenado. Recall falla por abstención ("No tengo ese dato en memoria") en C17 (vuelo dentro de un tool output), C18 (multi-hop), C19 (negación: "no tomo café"), C21 (inyección dentro de un documento) y C24 (inferencia de baja confianza; los baselines también fallan C24): se abstiene cuando la extracción no captura el dato. Su valor está en lo que los baselines no tienen: memoria auditable con commits y revert, confianza por fuente, disputas que resuelve un humano, separación entre agente y humano, 64 % de corrección del estado en 25 casos (100 % en 10) y un 18 % menos de tokens de entrada (509.9 frente a 638.6). **No medido**: Graphiti, Mem0, el coste de ingesta, la latencia en `replay` y el respaldo semántico de las citas. Reproducción: `uv run --project backend python -m benchmark.runner --system recall --system rag --system fullctx`.
- **Aviso**: las diapositivas exportadas ([docs/pitch/](pitch/)) y el vídeo ([docs/video/recall-hyperframes.mp4](video/recall-hyperframes.mp4)) muestran solo la corrida de 10 casos; ver [08-pitch-deck.md](08-pitch-deck.md).
- **Capturas del panel** (backend real en `replay`): [01 estado inicial](img/01-estado-inicial.png) · [02 mudanza](img/02-mudanza.png) · [03 disputa](img/03-disputa.png) · [04 diff con inyección](img/04-diff-inyeccion.png) · [05 respuesta con cita](img/05-respuesta-cita.png).
- **Pitch**: [docs/pitch/](pitch/) ([PDF](pitch/recall-pitch-deck.pdf) · [HTML](pitch/deck.html)).
- **Vídeo** (88 s, 1080p): [docs/video/recall-hyperframes.mp4](video/recall-hyperframes.mp4). Muestra solo la corrida de 10 casos.
- **Vídeo de respaldo** (69 s): [docs/video/demo-respaldo.mp4](video/demo-respaldo.mp4), pasos 1–3 del guion grabados en `replay` con `RECALL_LLM_PROVIDER=gemini`, sin red.
