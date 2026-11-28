# Cómo trabajamos (3 h 20 min de desarrollo)

## Ramas (git flow)
- `main`: solo versiones que se pueden enseñar. Siempre arranca y siempre pasa los tests. Recibe merges **solo desde `develop`** (o `hotfix/*`) en los hitos: 12:30 (hito 1), 14:00 (congelación) y la entrega.
- `develop`: rama de integración. Todo el trabajo entra aquí.
- `feature/<área>-<cosa>` sale de `develop` y vuelve a `develop` (p. ej. `feature/pipeline`, `feature/frontend-graph`). `hotfix/<cosa>` sale de `main` y vuelve a `main` y a `develop`.
- **Merge de las features a `develop` en cada sincronización** (11:30, 12:30, 13:40, 14:00). Una rama de más de 1 hora es un riesgo para la demo.
- Antes del merge: `git pull --rebase origin develop`, tests en verde y `npm run build` si tocaste el frontend. Merge con `--no-ff`.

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
