# demo

Material para que la demo de 3 minutos funcione **con o sin internet**. Guion: [docs/07-guion-demo.md](../docs/07-guion-demo.md). Plan B: [docs/10-riesgos.md](../docs/10-riesgos.md).

```
fixtures/
├── demo.db            semilla de la demo (usuario, Ana, Sofía, Atlas; 1 commit seed, 6 hechos)
└── llm-cache/         respuestas LLM grabadas y validadas para replay
scripts/
├── steps.json         pasos 1–3 del guion (episodios y preguntas con payloads exactos)
└── replay.py          grabación, verificación sin internet y API local de replay
```

**No tocar `fixtures/` sin avisar a D.** Si cambia un prompt o un episodio, hay que volver a grabar el caché (`python replay.py record`, ver [Grabar y comprobar la demo](#grabar-y-comprobar-la-demo)) y probar el modo replay sin wifi: el modo `record` y el modo `replay` los fija el propio script, no `RECALL_LLM_MODE`.

## Semilla y pasos del guion

```bash
cd backend
uv run recall-seed demo --db ../demo/fixtures/demo.db --force   # regenera demo.db (sin LLM)
uv run recall-seed demo                                         # siembra RECALL_DB_PATH si está vacía
```

- `fixtures/demo.db`: UN commit `seed` (`system:seed`) con 6 hechos activos de la fuente "Usuario (chat)" (`user_said`, trust 0.9, confianza 0.855): usuario vive en Medellín (desde 2026-01-10) y es alérgico a la penicilina (2026-02-03); Ana trabaja en Acme, reporta a Sofía y lidera Atlas, que vence el 2026-12-15. Lo define `backend/src/recall/demo_data.py`. Sin `--force`, el seed se niega si la BD ya tiene commits.
- `POST /api/demo/reset` (con `RECALL_DEMO=1`) copia `demo.db` sobre la BD de la API.
- `scripts/steps.json`: pasos 1–3 del guion. Cada `episodes[]` es el body tal cual de `POST /api/episodes` y cada `questions[]` el de `POST /api/recall`.

## Grabar y comprobar la demo

Desde la raíz del repositorio:

```bash
uv run --project backend python demo/scripts/replay.py record
uv run --offline --project backend python demo/scripts/replay.py replay
```

CLI real (`python demo/scripts/replay.py --help`):

```
usage: replay.py [-h] [--cache-dir CACHE_DIR] [--serve PUERTO] {record,replay}
```

- `record`: graba con el proveedor del `.env` y **solo publica** el caché si una
  segunda pasada desde una BD nueva logra repetir el recorrido sin red.
- `replay`: repite el recorrido en modo replay con el transporte HTTP externo
  bloqueado y termina con «Demo completa en replay con transporte HTTP externo
  bloqueado.».
- `replay --serve PUERTO`: sirve esa misma API aislada de replay en
  `127.0.0.1:PUERTO` para el panel. `--serve` exige `replay` (con `record` el
  script sale con error de argparse).
- `--cache-dir RUTA`: usa otro directorio de caché en lugar del `.env`; por
  defecto, `RECALL_REPLAY_DIR` (`../demo/fixtures/llm-cache`, resuelto desde
  `backend/`, es decir `demo/fixtures/llm-cache`). Vale con `record`, con
  `replay` y con `replay --serve`.

El modo `record`/`replay` lo fija el subcomando: `RECALL_LLM_MODE` del `.env` no
lo cambia (solo afecta a la API normal, fuera de este script).

La grabación usa el proveedor configurado en el `.env`. Para Gemini, configura
`RECALL_LLM_PROVIDER=gemini` y `GEMINI_API_KEY`. Usa la misma configuración de
modelos (`RECALL_GEMINI_MODEL_MAIN` y `RECALL_GEMINI_MODEL_FAST`, si las
personalizas) al grabar y al reproducir: la clave de la caché depende del texto
exacto del prompt y del modelo.

El comando restaura la semilla en una BD efímera y ejecuta los tres pasos por
REST. Los identificadores y la fecha usados por los prompts son reproducibles
en esta instancia. Antes de copiar archivos a `demo/fixtures/llm-cache/`, el
comando repite los pasos desde una BD nueva con el transporte HTTP externo
bloqueado y verifica la mudanza, la disputa, el rechazo auditado y las citas.
Se guardan las respuestas validadas y sus métricas, y la grabación se descarta si
algún JSON contiene la API key.

Con las dependencias ya instaladas, abre el panel usando la API aislada de replay:

```bash
uv run --offline --project backend python demo/scripts/replay.py replay --serve 8000
```

El panel de Vite apunta a `http://127.0.0.1:8000` por defecto (`RECALL_API_TARGET`
en `frontend/vite.config.ts`), así que el puerto del ejemplo encaja sin tocar nada.
Con el panel abierto en modo API real, abre **Demo**, carga la semilla y ejecuta
los pasos **1**, **2** y **3** en orden. Reinicia la demo para repetirlos.

Alternativa de contingencia sin el script (la API normal en modo `replay` sobre la
caché grabada de `gemini-3.5-flash-lite`; aquí sí manda `RECALL_LLM_MODE`):

```bash
cd backend
RECALL_LLM_MODE=replay RECALL_LLM_PROVIDER=gemini RECALL_DEMO=1 uv run recall-api
```
