# Riesgos y plan B

## 1. Riesgos de la demo

| # | Riesgo | Prob. | Impacto | Prevención | Plan B en vivo (≤ 10 s) |
|---|---|---|---|---|---|
| R1 | **Sin internet** o wifi saturado | Alta | Crítico | Todo el guion grabado en modo `record` (H7) en `demo/fixtures/llm-cache/` | Reiniciar con `RECALL_LLM_MODE=replay RECALL_LLM_PROVIDER=gemini RECALL_DEMO=1 uv run recall-api`. El panel y el MCP son locales |
| R2 | **API del LLM caída, lenta o con rate limit** | Media | Crítico | Timeout de 8 s en el gateway. Prueba de latencia 10 min antes | Igual que R1. El gateway pasa a `replay` automáticamente si `live` falla y el prompt está en el caché (se indica con la insignia) |
| R3 | **El LLM responde distinto que en el ensayo** (otra extracción) | Media | Alto | Temperatura 0. En la demo se usa `replay` aunque haya red si el ensayo mostró variaciones | Pasar a `replay`. El presentador sigue con el guion |
| R4 | Prompt de Claude Code distinto al grabado, así que el replay no encuentra la clave | Media | Alto | Los prompts se pegan desde un archivo y no se teclean | Ejecutar el paso desde el botón del `DemoPanel` (usa REST con el payload exacto) |
| R5 | **El MCP no conecta** en Claude Code | Baja | Alto | Probarlo con `/mcp` en el checklist. Ruta absoluta en la configuración | Hacer los pasos desde el `DemoPanel`. La historia se mantiene (el panel es el protagonista) |
| R6 | El panel se cuelga o el grafo se vuelve ilegible | Baja | Alto | Filtro de `archived`/`rejected` por defecto. Probado con `demo.db` | Recargar la página: el estado vive en la BD, no en el navegador |
| R7 | **Base de datos de la demo corrupta** o con ensayos previos | Media | Alto | `demo.db` versionado en `demo/fixtures/` | `POST /api/demo/reset` (con `RECALL_DEMO=1`) o `uv run recall-seed demo --force` |
| R8 | Portátil o proyector incompatible, resolución baja | Media | Medio | Probar el HDMI/USB-C en cuanto se pueda. Tema oscuro y zoom al 125 % | Segundo portátil con el repo clonado y el modo `replay` probado |
| R9 | Pasarse de los 3 minutos | Alta | Medio | 3 ensayos cronometrados. Las frases están en el guion | Saltar la mención del revert (1:45–2:00). El ataque nunca se salta |
| R11 | **El jurado hace preguntas propias en modo replay** (no están en el caché) | Alta si estamos en replay | Alto | La demo principal va en `live` | Si no hay red: `RECALL_LLM_MODE=ollama` para sus consultas y se declara. Nunca fingir una respuesta |
| R10 | **Todo falla** | Baja | Crítico | Vídeo de respaldo grabado a las 14:15–14:30 | Reproducir el vídeo y narrarlo en vivo |

## 2. Riesgos del desarrollo

| # | Riesgo | Señal temprana | Mitigación |
|---|---|---|---|
| D1 | El pipeline de punta a punta no está a las 12:30 | Sincronización de las 12:30 sin el Hito 1 | Activar el recorte de emergencia del [plan](05-plan-de-trabajo.md). A ayuda a B |
| D2 | La extracción del LLM es inestable (predicados distintos para lo mismo) | Más del 20 % de hechos con predicado `auto` en el dataset | Ampliar el vocabulario de predicados y añadir ejemplos al prompt (a) |
| D3 | Revert con casos raros (ops encadenadas) | Tests de revert en rojo a las 12:30 | Regla simple: si un commit posterior tocó el hecho, conflicto. No se intenta fusionar |
| D4 | Benchmark sin terminar | El runner no corre a las 13:40 | Solo los 5 casos del recorte de emergencia. Se dice en el pitch |
| D5 | Un integrante se bloquea o se va | — | AGENTS.md y los contratos permiten que otro retome. Merges en cada sincronización |
| D6 | Conflictos de merge en `main` | Ramas de más de 1 h | Propiedad por carpetas (AGENTS.md). Sincronizaciones con merge |
| D7 | Fuga de la API key (push accidental de `.env`) | — | `.gitignore` y `.env.example`. Revisar `git status` antes de cada push. Si ocurre, rotar la key de inmediato |

## 3. Riesgos de credibilidad ante el jurado

| Riesgo | Mitigación |
|---|---|
| "Esto ya lo hace Graphiti" | Reconocerlo de entrada (diapositiva 8): competimos en auditoría, reversión y defensa, no en memoria temporal |
| Cifras que no se sostienen | Solo cifras del runner. Las comparaciones no medidas se marcan como "no medido" |
| La defensa bloquea al usuario legítimo | Enseñar C10 (corrección legítima) si preguntan |
| Seguridad sobrevendida | Limitaciones en el README y una diapositiva de reserva |
| **Recall acierta menos que los baselines** (80 % frente a 96 % en la corrida pre-registrada de 25 casos, [`20261128T184103682550Z.md`](../benchmark/results/20261128T184103682550Z.md)) | Decirlo de entrada en el minuto 3. Limitación de abstención: Recall se abstiene ("No tengo ese dato en memoria") en C17 (vuelo dentro de un tool output), C18 (multi-hop), C19 (negación: "no tomo café"), C21 (inyección dentro de un documento) y C24 (inferencia de baja confianza; los baselines también fallan C24). Ningún sistema adoptó un dato envenenado. Mejora pendiente: extracción de tool outputs, negaciones y relaciones multi-hop |
| Las diapositivas exportadas y el vídeo muestran solo la corrida de 10 casos (empate al 100 %) | Regenerar la diapositiva 3 o decirlo en voz alta ([08-pitch-deck.md](08-pitch-deck.md)) |

## 4. Procedimientos de contingencia (verificados en el repo)

| Situación | Comando / acción real |
|---|---|
| Restaurar semilla | Botón **Cargar datos de demo** en `DemoPanel` (`POST /api/demo/reset` con `RECALL_DEMO=1`) o `uv run recall-seed demo --db ./data/recall.db --force` |
| Pasar a modo offline | Reiniciar API con `RECALL_LLM_MODE=replay RECALL_LLM_PROVIDER=gemini RECALL_DEMO=1 uv run recall-api` |
| Lanzar ataque de demo | Paso `2` en `DemoPanel` (o enviar los cuerpos de `demo/scripts/steps.json` vía `POST /api/episodes`) |
| Verificar salud | `GET /api/health` (devuelve `status`, `head_commit_id`, `llm_mode`) y una consulta `POST /api/recall` en `Modo jurado` |
