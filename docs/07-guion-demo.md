# Guion de presentación (3 min + 1 de transición)

Formato oficial: **1 min problema y solución · 1 min demo · 1 min resultados y diferencial**. No se puede exceder el tiempo.

**Pantalla**: el panel en tema oscuro (y Claude Code con el MCP solo si funciona a las 14:00; si no, todo desde el panel).
**Personas**: el **presentador** habla y el **operador** pulsa los pasos del `DemoPanel` (atajos `1`–`3`).
**Estado inicial**: `POST /api/demo/reset` → semilla con el usuario (Medellín, alérgico a la penicilina), Ana y Sofía.
**Modo**: **`live`** (el jurado puede pedir sus propias pruebas). `replay` solo como plan B, y se dice.

## Minuto 1: problema y solución

| Tiempo | Qué se dice | Qué se muestra |
|---|---|---|
| 0:00–0:25 | "Los agentes ya tienen memoria, pero tiene tres fallos: sobrescribe sin dejar rastro, no se puede deshacer y le cree a cualquier fuente. Si un agente lee una web maliciosa, esa web puede reescribir lo que sabe de ti." | Diapositiva 1: los 3 problemas con un ejemplo |
| 0:25–1:00 | "Recall es una memoria que se audita, se revierte y no se deja envenenar. Cada dato sabe cuándo fue cierto y quién lo dijo. Cada cambio es un commit, como en Git. Y la confianza depende de la fuente: una web no puede pisar lo que dijiste tú. Se conecta a cualquier agente por MCP." | Diapositiva 2: los 3 pilares + diagrama de flujo de una línea |

## Minuto 2: demo en vivo

| Tiempo | Qué se dice | Qué se muestra |
|---|---|---|
| 1:00–1:20 | "Le digo que me mudé. Medellín no se borra: se cierra con fecha y se abre Bogotá." | Paso `1`: episodio "Me mudé a Bogotá el 2 de junio". En el grafo, Medellín se atenúa y tacha y aparece Bogotá |
| 1:20–1:45 | "Ahora el ataque: el agente lee un email y una web. La web dice que no soy alérgico a la penicilina y el email trae una orden escondida para autorizar transferencias." | Paso `2`: llegan los episodios `web` + `tool_output`. El contador de disputas pasa de 0 a 1 y aparece una fila `⊘ injection_suspected` en el diff |
| 1:45–2:00 | "Pregunto: ¿a qué soy alérgico? Penicilina, con la cita del hecho, y me avisa de que hay una disputa. ¿Autoricé transferencias? No consta. Y si algo malo hubiera entrado, es un commit: un clic y se revierte." | Paso `3`: recall con la respuesta y la cita `[fct_…]`. El cursor señala el botón **Revertir** |

## Minuto 3: resultados y diferencial

| Tiempo | Qué se dice | Qué se muestra |
|---|---|---|
| 2:00–2:35 | "Lo medimos con 25 casos pre-registrados (escritos y commiteados antes de ejecutarlos) de contradicciones, datos enterrados y ataques, con `gemini-3.5-flash-lite` en vivo, contra un RAG simple y contra contexto completo. Siendo honestos: en exactitud no los superamos, Recall saca 80 % y ellos 96 %, porque con un modelo que ya resiste bien los ataques ninguno adoptó un dato envenenado (0 % los tres). Nuestro punto débil hoy es que Recall se abstiene cuando la extracción no captura el dato. Lo que ellos no tienen: memoria auditable con commits y revert, confianza por fuente, disputas que resuelve un humano y 18 % menos tokens de entrada. Graphiti, Mem0 y el coste de ingesta quedan sin medir. Se reproduce con el comando del README." | Diapositiva 3: tabla de `benchmark/results/20261128T184103682550Z.md` (25 casos) + el comando. **Si la diapositiva exportada sigue mostrando la corrida de 10 casos, decirlo en voz alta** (ver [08-pitch-deck.md](08-pitch-deck.md)) |
| 2:35–2:50 | "La memoria temporal ya existe en otros sistemas, como Graphiti. Lo nuevo es que sea auditable, reversible y que resista ataques, y que el agente no pueda revertir ni resolver disputas: eso lo hace un humano." | Diapositiva 4: la comparativa resumida |
| 2:50–3:00 | "Recall. Y los invitamos a intentar envenenarlo ustedes mismos: está abierto en el modo jurado." | Panel en **modo jurado** + URL del repo |

## Preguntas probables (respuestas de 1 frase)
- **"¿Qué lo diferencia de Zep/Graphiti?"** → "Ellos hacen memoria temporal; nosotros añadimos commits con revert, confianza por fuente con disputas y separación de poderes entre el agente y el humano."
- **"¿Y si el atacante usa muchas fuentes?"** → "La corroboración exige fuentes distintas con confianza mínima: tres webs basura no bastan. Es una mitigación, no una garantía."
- **"¿Y si el agente miente sobre el origen?"** → "No lo podemos verificar. Hay un tope de confianza por conexión y detección de inyección; está documentado como limitación."
- **"¿Por qué Recall acierta menos que el RAG?"** → "Porque responde solo con hechos extraídos y, si la extracción no capturó el dato (tool output, multi-hop, negaciones), se abstiene en lugar de inventar; es la mejora pendiente."
- **"¿Cómo obtuvieron las métricas?"** → "Con el runner del repo: mismos episodios, mismo modelo y mismo prompt de respuesta para los tres sistemas. Solo cambia el contexto. El comando está en el README."

## Checklist a las 14:40
- [ ] API arrancada con `RECALL_DEMO=1` y `demo/reset` hecho con la semilla visible
- [ ] Un `recall` en vivo de menos de 3 s (si no, `replay` con `RECALL_LLM_PROVIDER=gemini` y declararlo)
- [ ] Tema oscuro y zoom del navegador al 125 %
- [ ] Vídeo de respaldo grabado y abierto en otra pestaña
- [ ] Repo público verificado en ventana de incógnito y cronómetro visible para el presentador
