# Comparativa con la competencia

> **Aviso**: esta tabla se basa en conocimiento general de estos proyectos y **no ha sido verificada** contra su documentación actual. Todo lo marcado como *por verificar* debe comprobarse (docs oficiales o repo) antes de ponerlo en el deck. No se incluyen cifras de rendimiento de terceros.
> Responsable de verificarlo: D, antes de las 14:00 (si no da tiempo, en el deck solo se usa §2 "Qué hacemos distinto", que no depende de datos de terceros). Al verificar cada celda, se anota la fuente (URL) en §3.

## 1. Tabla

Leyenda: **Sí** = característica central conocida · **Parcial** = existe de forma limitada o indirecta · **No conocido** = no sabemos de esa característica (no implica que no exista) · *pv* = por verificar.

| Capacidad | Zep / Graphiti | Mem0 | Letta (ex-MemGPT) | Cognee | Supermemory | **Recall** |
|---|---|---|---|---|---|---|
| Memoria en grafo de conocimiento | Sí (*pv*: detalles) | Parcial: modo grafo opcional (*pv*) | No conocido (bloques de memoria y archivo) | Sí (*pv*) | *pv* | Sí (aristas S-P-O en SQLite) |
| Hechos con validez temporal | Sí: aristas con intervalo de validez (*pv*: nombres de campos) | *pv* | No conocido | *pv* | *pv* | Sí: bi-temporal (`valid_from`/`valid_to` + `recorded_at`) |
| Contradicción → invalidar sin borrar | Sí: invalida aristas en lugar de borrarlas (*pv*) | Parcial: el LLM decide ADD/UPDATE/DELETE (*pv*); historial de cambios (*pv*) | No conocido | *pv* | *pv* | Sí: cierre temporal; `DELETE` prohibido por diseño |
| Procedencia por hecho (fuente, episodio) | Parcial: enlace a episodios (*pv*) | *pv* | *pv* | *pv* | *pv* | Sí: fuente, episodio, cita literal y commit |
| Versionado tipo Git (commits, diff, revert) | No conocido | No conocido (historial por memoria *pv*) | No conocido | No conocido | No conocido | **Sí** |
| Viaje en el tiempo al estado de un commit | No conocido (sí consultas por fecha de validez *pv*) | No conocido | No conocido | No conocido | No conocido | **Sí** (`as_of_commit` y `valid_at`) |
| Confianza por fuente / estado "en disputa" | No conocido | No conocido | No conocido | No conocido | No conocido | **Sí** |
| Detección de inyección en contenido memorizado | No conocido | No conocido | No conocido | No conocido | No conocido | **Sí** (heurística LLM + política) |
| Operaciones peligrosas solo para humanos | No conocido | No conocido | No conocido | No conocido | No conocido | **Sí** (MCP sin revert ni resolve) |
| Servidor MCP | Sí, Graphiti MCP (*pv*) | Sí, OpenMemory MCP (*pv*) | *pv* | *pv* | *pv* | Sí |
| Ciclo de consolidación en segundo plano | *pv* | *pv* | *pv* (agentes durmientes) | *pv* | *pv* | Sí (dedup, olvido, resúmenes) |
| Búsqueda semántica con embeddings | Sí (*pv*) | Sí (*pv*) | Sí (*pv*) | Sí (*pv*) | Sí (*pv*) | **No** en el MVP (FTS5); P1 |
| Madurez / producción | Productos usados en producción (*pv*) | Productos usados en producción (*pv*) | Productos usados en producción (*pv*) | *pv* | *pv* | Prototipo de hackatón |

## 2. Qué hacemos distinto (y qué no)

**Distinto:**
1. **Memoria como repositorio**: cada cambio es un commit con before/after. Se puede hacer diff, revert y viaje en el tiempo por commit, no solo por fecha de validez.
2. **Defensa contra envenenamiento integrada en la escritura**: la confianza por fuente decide si un dato nuevo puede reemplazar a otro. Lo dudoso queda en disputa y es visible, no se descarta en silencio.
3. **Separación de poderes**: el agente escribe y lee; revertir y resolver disputas es cosa de humanos.
4. **Decisión determinista**: el LLM clasifica y la política, en código testeable, decide.

**No es distinto (no lo vendemos como novedad):**
- La memoria temporal en grafo y la invalidación de hechos contradichos ya existen (Graphiti, según lo que sabemos; *pv*).
- La extracción de hechos con LLM y la exposición por MCP son prácticas comunes.

**En qué son mejores ellos hoy:**
- Madurez, escala, recuperación semántica con embeddings, integraciones y SDKs.
- Benchmarks públicos propios (*pv*: no los citamos sin verificar).

## 3. Fuentes verificadas

| Celda | Afirmación | URL | Fecha de verificación | Quién |
|---|---|---|---|---|
| — | — | — | — | — |
