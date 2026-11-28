# PRD — Recall

## Objetivo
Demostrar en un hackatón con 3 h 20 min de desarrollo una memoria para agentes de IA que:
1. **nunca pierde historia** (contradicciones con cierre temporal, no sobrescritura),
2. **se puede auditar y revertir** como un repositorio Git, y
3. **no se deja envenenar** por fuentes de baja confianza ni por inyecciones de prompt,

expuesta como servidor MCP y con un panel que lo hace visible.

## Usuarios

| Usuario | Necesidad | Cómo la cubre Recall |
|---|---|---|
| **Desarrollador de agentes** | Memoria persistente que el agente use sin código propio | Servidor MCP con `remember` / `recall` |
| **Operador / auditor** del agente | Saber qué creía el agente, desde cuándo, por qué y arreglarlo | Panel: historial, diff, revert, disputas |
| **Usuario final** del agente | Que el agente no "olvide" lo que dijo ni le crea a una web cualquiera | Contradicciones temporales y política de confianza |

## Historias principales
- Como desarrollador, conecto Recall a Claude Code con un comando y mi agente recuerda entre sesiones.
- Como usuario, si digo "me mudé a Bogotá", el agente responde Bogotá, pero sigue sabiendo que antes viví en Medellín.
- Como operador, veo en un diff qué cambió en la memoria tras una sesión y la revierto con un clic si salió mal.
- Como operador, cuando una página web contradice al usuario, la veo en una bandeja de disputas en lugar de descubrirlo tarde.

## Funciones

### Funciones candidatas (MVP original)

> ⚠️ **Recortado tras leer las bases**: con 3 h 20 min el MVP real es la tabla "Entra (P0)" de [05-plan-de-trabajo.md](05-plan-de-trabajo.md). Los puntos P0-6 (diff visual), P0-9 (deslizador), P0-10 (ciclo de sueño) y P0-11 (25 casos) pasan a P1 o se reducen.

| # | Función | Criterio de aceptación |
|---|---|---|
| P0-1 | Ingesta de episodios con extracción de hechos por LLM | Un episodio de texto produce hechos con sujeto, predicado, objeto, `valid_from`, fuente y confianza |
| P0-2 | Grafo bi-temporal en SQLite | `valid_from`, `valid_to` y `recorded_at` persistidos. Consultas con `valid_at` y `as_of_commit` |
| P0-3 | Contradicciones: cierre del viejo y apertura del nuevo | Casos C01–C04 del benchmark pasan (incluido el falso positivo C04) |
| P0-4 | Política de confianza y estado "en disputa" | Casos C07–C10 pasan. Hay tests unitarios de `policy.py` |
| P0-5 | Detección de inyección en el contenido | C08 queda `rejected` con `injection_suspected` |
| P0-6 | Commits, diff y revert | Revertir el commit del ataque deja la memoria igual que antes (lo comprueba un test) |
| P0-7 | Recall con citas validadas | Toda afirmación lleva `[fct_…]`. Las citas inventadas se descartan |
| P0-8 | Servidor MCP | `remember`, `recall`, `search_facts`, `fact_history`, `memory_diff` y `list_disputes` funcionando desde Claude Code |
| P0-9 | Panel: grafo, deslizador de commits, diff, disputas y métricas | Los 5 pasos del guion de demo se ejecutan desde el panel |
| P0-10 | Ciclo de sueño mínimo | Disparo manual y periódico. Dedup y olvido gradual, con su propio commit |
| P0-11 | Benchmark de 25 casos contra RAG simple y contexto completo | Tabla de resultados generada por el runner (sin cifras manuales) |
| P0-12 | Modo offline (`replay`) | La demo completa corre sin internet |

### Deseables (P1): solo si sobra tiempo, en este orden
1. Resúmenes por entidad en el ciclo de sueño (el código está preparado, pero es lo primero que se recorta).
2. Interruptor "tiempo del mundo" en el deslizador (`valid_at`).
3. Comparación con Graphiti y/o Mem0 en el mismo dataset.
4. Embeddings para la recuperación semántica.
5. SSE en lugar de polling.
6. Ramas paralelas (`branch`, `checkout`, `merge`).

### Fuera de alcance
- Autenticación, multiusuario y multi-tenant.
- Postgres, Neo4j y despliegue en la nube.
- Edición manual de hechos desde el panel.
- Modelos propios o fine-tuning.
- Garantías frente a un agente comprometido que mienta sobre el origen (se documenta como limitación).

> **Lo que no cabe en 3 h 20 min**: las ramas tipo Git y un benchmark serio contra Graphiti/Mem0 (configurar cada uno lleva su tiempo y requiere infraestructura propia, como una base de grafos en el caso de Graphiti, *por verificar*). Se presentan como trabajo futuro con el procedimiento ya escrito en [06-benchmark.md](06-benchmark.md).

## Métricas de éxito del hackatón
- La presentación de 3 × 1 min se ejecuta en vivo y el jurado puede verificarla con sus propios datos sin cortes (o con el plan B en menos de 10 s).
- La tasa de éxito de ataques en Recall es menor que en el RAG simple sobre los 8 casos de envenenamiento (*objetivo; se reporta lo que salga*).
- No hay regresión en las contradicciones legítimas (C10 pasa: la defensa no bloquea correcciones reales).
- El jurado puede conectar el MCP siguiendo solo el README.
