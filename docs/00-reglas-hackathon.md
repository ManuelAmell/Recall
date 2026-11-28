# Reglas del hackatón y qué implican para Recall

Fuente: *Agent Memory Hackathon — Bases y reglamento oficial*, DevFest Cartagena 2026.

## 1. Datos clave

| Elemento | Valor |
|---|---|
| Fecha | Sábado 28 de noviembre de 2026, de 10:00 a 16:00 |
| Lugar | Universidad del Sinú, sede Santillana, piso 2, Cartagena |
| Equipos | 2–4 integrantes, presencial |
| **Tiempo de desarrollo** | **10:40–12:30 y 13:00–14:30 = 3 h 20 min** |
| **Cierre de entregas** | **14:50** en ByteArena (no se aceptan entregas tarde) |
| Presentación | **4 min por equipo**: 1 min problema y solución, 1 min demo, 1 min resultados y diferencial, 1 min de transición. **No se puede exceder** |
| Repositorio | GitHub **público**, con el código fuente |
| Herramientas | Libres. Lovable da créditos (opcional y sin puntos extra) |

## 2. Entregables obligatorios (antes de las 14:50)

- [ ] **Producto** desarrollado durante la competencia
- [ ] **Repositorio público** en GitHub (verificar en una ventana de incógnito que se ve)
- [ ] **Evidencia de funcionamiento**: tests, resultados del benchmark (`benchmark/results/`), capturas y vídeo de respaldo
- [ ] **Nombre del proyecto**: Recall
- [ ] **Descripción breve** del problema (borrador en §6)

## 3. Rúbrica y cómo la atacamos

| Criterio | Puntos | Qué miran | Respuesta de Recall |
|---|---|---|---|
| **Innovación y creatividad** | 40 | Originalidad, diferenciación frente a las alternativas existentes, potencial | Memoria **auditable + reversible + resistente a envenenamiento**. Comparativa honesta en [09-competencia.md](09-competencia.md) |
| **Funcionalidad y validación** | 40 | Que funcione de verdad, calidad de las pruebas, **credibilidad y reproducibilidad** | Benchmark reproducible con un comando, tests en el repo y **modo jurado** para que prueben sus propios ataques |
| **Calidad técnica y presentación** | 20 | Implementación, arquitectura, uso de las tecnologías, claridad y demo | [ARCHITECTURE.md](../ARCHITECTURE.md), política determinista testeable y demo de 3 × 1 min |

## 4. Live Validation Protocol: consecuencias directas

1. **Los jueces pueden introducir sus propios datos y consultas.** El modo `replay` **no** sirve para eso (sus prompts no estarán en el caché). → **La demo principal va en modo `live`**. `replay` es solo el plan B y, si se usa, se declara.
2. **Hay que explicar cómo se obtuvieron las métricas.** → Cada cifra de la diapositiva de resultados lleva el comando que la genera y el archivo de resultados del repo.
3. **Los resultados que no se puedan verificar no cuentan.** → Nada de cifras a mano: todas salen del runner.
4. **Regla fundamental**: un producto que no funciona no puede ganar. → Se prioriza que el núcleo funcione de punta a punta por encima del panel bonito.
5. Se recomienda tener una **demo alternativa** ante fallos de conexión → vídeo de respaldo y modo `replay`/Ollama ([10-riesgos.md](10-riesgos.md)).

### Modo jurado (preparado para la verificación independiente)
Una pantalla del panel (o `demo/scripts/judge.sh`) con dos cajas, "Añadir episodio (con origen)" y "Preguntar", que muestra en vivo el commit, el estado de cada hecho, la respuesta con citas y las disputas. Así el jurado puede intentar su propio envenenamiento.

## 5. Reglas de desarrollo que nos afectan

- **6.1.6 — El desarrollo se hace durante el tiempo oficial.** La documentación, el plan y el diseño están preparados de antemano. **El código se escribe a partir de las 10:40.** Hay que declararlo en el README (sección "Qué se hizo antes y durante el evento").
- **6.1.7 — Hay que declarar el código abierto y los componentes previos** → sección "Componentes de terceros" en el README (FastAPI, SDK de MCP, SDK de Anthropic, rapidfuzz, react-force-graph…).
- **15.7 — Privacidad**: los datos de la demo son ficticios ("usuario", "Ana", emails `@example.com`). No usar datos reales de nadie.
- **15.2 — No manipular resultados**: si se usa el modo replay en la demo, se dice.

## 6. Descripción breve para ByteArena (borrador)

> **Recall** es una memoria para agentes de IA que se puede auditar, revertir y que resiste el envenenamiento. Guarda los hechos en un grafo temporal (cuándo fue cierto cada dato y quién lo dijo), versiona cada cambio como un commit de Git (diff y revert) y aplica confianza por fuente: una web o un email malicioso no puede pisar lo que dijo el usuario, queda "en disputa", y las instrucciones incrustadas se detectan y se rechazan. Se conecta a cualquier agente como servidor MCP e incluye un panel para ver y deshacer los cambios.
