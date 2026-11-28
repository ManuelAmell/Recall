-- Marca persistente del canal de entrada de una fuente (invariante 4, H2).
-- Aditiva y sin migración destructiva: las filas existentes quedan a 0.
-- remember(via_mcp=True) la pone a 1 al crear o reutilizar la fuente; el ciclo de sueño
-- excluye esas fuentes de las corroboraciones para que el agente no pueda promocionar
-- una disputa inventando "documentos" por MCP.
ALTER TABLE sources ADD COLUMN via_mcp INTEGER NOT NULL DEFAULT 0;
