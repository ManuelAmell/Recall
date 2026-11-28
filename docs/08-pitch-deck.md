# Diapositivas (4 + 1 de reserva)

Formato oficial de 3 × 1 min: no da para más de 4 diapositivas. Regla: **una idea por diapositiva**, máximo 15 palabras en pantalla y cifras solo del runner.

| # | Minuto | Título | Mensaje | Contenido visual |
|---|---|---|---|---|
| 1 | 1 | **El problema** | La memoria de los agentes sobrescribe en silencio, no se puede deshacer y le cree a cualquiera. | 3 iconos: 🗑️ sobrescribe · ↩️ sin deshacer · ☠️ envenenable. Ejemplo: "una web cambió la alergia del usuario" |
| 2 | 1 | **Recall** | Memoria auditable, reversible y resistente a envenenamiento, conectable por MCP. | Los 3 pilares + flujo `episodio → hechos → política de confianza → commit` |
| — | 2 | *(demo en vivo, sin diapositiva)* | | Panel |
| 3 | 3 | **Resultados** | Medido con 10 casos frente a un RAG simple y el contexto completo, y reproducible. | Tabla generada por el runner **tal cual** + el comando para reproducirla. Lo no medido dice "no medido". Incluye el coste de ingesta (donde Recall es peor) |
| 4 | 3 | **Lo nuevo** | La memoria temporal ya existe; lo nuevo es la auditoría, la reversión, la defensa y el humano en control. | 4 viñetas de [09-competencia.md §2](09-competencia.md) + URL del repo/QR + "pruébenlo: modo jurado" |
| R | — | *Reserva: limitaciones* | Origen no verificable, sybil y escala de SQLite. | Solo si preguntan |

Equivalencia con la rúbrica: la diapositiva 1 + la 2 cubren el problema y el objetivo (Live Validation 1). La demo + la 3 cubren la evidencia (Live Validation 2). El modo jurado cubre la verificación independiente (Live Validation 3).
