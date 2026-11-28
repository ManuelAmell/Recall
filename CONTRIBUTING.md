# Cómo trabajamos (3 h 20 min de desarrollo)

## Ramas
- `main` siempre arranca y siempre pasa los tests. Es lo que se enseña si todo lo demás falla.
- Ramas cortas: `feat/<área>-<cosa>`, `fix/<cosa>` (p. ej. `feat/pipeline-contradictions`).
- **Merge a `main` en cada sincronización** (11:30, 12:30, 13:40, 14:00). Una rama de más de 1 hora es un riesgo para la demo.
- Antes del merge: `git pull --rebase origin main`, tests en verde y `npm run build` si tocaste el frontend.

## Commits
Convencionales y en español: `feat: detección determinista de contradicciones`, `fix: revert con conflicto devolvía 500`, `test: casos C07-C10 de la política`.

## Contratos (ya congelados antes del evento)
Nadie programa contra suposiciones. Están congelados desde antes del evento:
1. El esquema SQL y los modelos Pydantic (A): [docs/02-modelo-de-datos.md](docs/02-modelo-de-datos.md)
2. Los endpoints REST y las tools MCP (A + B + C): [docs/03-api-mcp.md](docs/03-api-mcp.md)
3. Los esquemas JSON de los prompts (B): [docs/04-prompts.md](docs/04-prompts.md)

Para cambiar un contrato durante el evento, se avisa en el canal del equipo y se actualiza el doc en el mismo PR.

## Revisión
- Cambios en `domain/policy.py`, `versioning/` o `mcp/`: los revisa otra persona antes del merge (5 minutos bastan).
- El resto: auto-merge si los tests pasan.

## Definición de terminado
- [ ] Tests en verde y cobertura del núcleo ≥ 80 %
- [ ] `ruff` limpio / `npm run build` OK
- [ ] Si cambia un contrato, el doc está actualizado
- [ ] Funciona en modo `replay` (sin internet)
