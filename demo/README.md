# demo

Material para que la demo de 3 minutos funcione **con o sin internet**. Guion: [docs/07-guion-demo.md](../docs/07-guion-demo.md). Plan B: [docs/10-riesgos.md](../docs/10-riesgos.md).

```
fixtures/
├── demo.db            semilla de la demo (usuario, Ana, Sofía, Atlas; 1 commit seed, 6 hechos)
└── llm-cache/         respuestas LLM grabadas (modo record) para el modo replay
scripts/
└── steps.json         pasos 1–3 del guion (episodios y preguntas con payloads exactos)
```

**No tocar `fixtures/` sin avisar a D.** Si cambia un prompt o un episodio, hay que volver a grabar el caché (`RECALL_LLM_MODE=record`) y probar el modo replay sin wifi.

## Semilla y pasos del guion

```bash
cd backend
uv run recall-seed demo --db ../demo/fixtures/demo.db --force   # regenera demo.db (sin LLM)
uv run recall-seed demo                                         # siembra RECALL_DB_PATH si está vacía
```

- `fixtures/demo.db`: UN commit `seed` (`system:seed`) con 6 hechos activos de la fuente "Usuario (chat)" (`user_said`, trust 0.9, confianza 0.855): usuario vive en Medellín (desde 2026-01-10) y es alérgico a la penicilina (2026-02-03); Ana trabaja en Acme, reporta a Sofía y lidera Atlas, que vence el 2026-12-15. Lo define `backend/src/recall/demo_data.py`. Sin `--force`, el seed se niega si la BD ya tiene commits.
- `POST /api/demo/reset` (con `RECALL_DEMO=1`) copia `demo.db` sobre la BD de la API.
- `scripts/steps.json`: pasos 1–3 del guion. Cada `episodes[]` es el body tal cual de `POST /api/episodes` y cada `questions[]` el de `POST /api/recall`.
- Contingencia offline (`replay` con la caché grabada de `gemini-3.5-flash-lite`):
  ```bash
  cd backend
  RECALL_LLM_MODE=replay RECALL_LLM_PROVIDER=gemini RECALL_DEMO=1 uv run recall-api
  ```
