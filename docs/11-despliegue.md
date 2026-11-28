# Despliegue: panel en Vercel + API en un host con disco

Dos piezas separadas:

| Pieza | Dónde | Qué es |
|---|---|---|
| Panel | Vercel | Build estático de Vite (`frontend/`), sin servidor |
| API + MCP | Render/Railway/Fly | Contenedor (`backend/Dockerfile`) con disco persistente para SQLite |

La API usa SQLite: **necesita un disco que sobreviva a los reinicios**. En el plan gratuito
de Render el servicio se duerme y el disco de pago (Starter) es necesario; en Railway hay
volúmenes y en Fly, volúmenes por máquina.

## 1. API en Render

1. En Render: **New → Blueprint**, elige el repo. `render.yaml` (raíz) ya define el
   servicio `recall-api`: Docker, `rootDir: backend`, disco `recall-data` en `/data`,
   healthcheck `/api/health`.
2. Rellena las variables marcadas `sync: false` (nunca están en el repo):
   - `GEMINI_API_KEY`: tu clave de Google AI Studio.
   - `RECALL_ADMIN_TOKEN`: inventa una cadena larga y aleatoria (p. ej. `openssl rand -hex 32`).
   - `RECALL_CORS_ORIGINS`: los dominios del panel, separados por comas. Incluye
     `https://<proyecto>.vercel.app` (lo sabrás tras el paso 2) y, si desarrollas en local,
     `http://localhost:5173,http://127.0.0.1:5173`.
3. El resto ya viene en `render.yaml`:

| Variable | Valor | Para qué |
|---|---|---|
| `RECALL_LLM_PROVIDER` | `gemini` | Proveedor del LLM |
| `RECALL_LLM_MODE` | `live` | Respuestas reales (no hace falta la caché de replay) |
| `RECALL_DB_PATH` | `/data/recall.db` | La BD vive en el disco persistente |
| `RECALL_API_HOST` | `0.0.0.0` | Escucha fuera del contenedor |
| `RECALL_SEED_ON_START` | `1` | Siembra la demo si la BD no tiene commits |
| `RECALL_RATE_LIMIT_PER_MIN` | `20` | Límite por IP en las rutas que gastan LLM |
| `RECALL_TRUST_PROXY` | `1` | Usa `X-Forwarded-For` (Render está delante) |
| `RECALL_SLEEP_INTERVAL_SECONDS` | `0` | Sin ciclo de sueño automático (se lanza a mano) |

4. Deploy. Comprueba `https://<servicio>.onrender.com/api/health` → `{"status":"ok",…}`.
5. Apunta la URL, con `/api` al final: `https://<servicio>.onrender.com/api`.

**Railway** (alternativa): nuevo servicio desde el repo, *Root Directory* `backend`,
*Builder* Dockerfile, volumen montado en `/data`, y las mismas variables. Railway inyecta
`PORT`; el contenedor lo prefiere a `RECALL_API_PORT`.

## 2. Panel en Vercel

1. **Add New → Project**, importa el repo.
2. *Root Directory*: `frontend`. Framework: Vite (lo detecta solo). `frontend/vercel.json`
   ya pone el build (`npm run build`), la salida (`dist`) y el rewrite SPA a `index.html`.
3. Variable de entorno (Production, Preview y Development):
   `VITE_API_URL=https://<servicio>.onrender.com/api` (con `/api`).
4. Deploy. Vercel da `https://<proyecto>.vercel.app`.

`VITE_API_URL` se compila dentro del bundle: si la cambias, hay que **redeployar**.

## 3. CORS

La API solo acepta los orígenes de `RECALL_CORS_ORIGINS` (ya lo pediste en el paso 1). Si
despliegas Vercel después, vuelve a Render y añade el dominio del panel
(sin barra final y separado por comas si hay varios), p. ej.:

```
RECALL_CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173,https://<proyecto>.vercel.app
```

Si el panel dice "Sin conexión con el backend", mira la consola del navegador: un error de
CORS (no un 401) casi siempre es esto.

## 4. Qué exige token y qué no

Con `RECALL_ADMIN_TOKEN` definido, las operaciones de humano exigen
`Authorization: Bearer <token>`:

`POST /api/commits/{id}/revert`, `POST /api/disputes/{id}/resolve`, `PATCH /api/sources/{id}`,
`POST /api/demo/reset`, `POST /api/episodes/{id}/reingest` y `POST /api/sleep/run`.

Sin token (local) siguen abiertas. Siempre públicas: lecturas, `POST /api/episodes` y
`POST /api/recall` (modo jurado). Sin cabecera, esas seis rutas responden
`401 {"error":{"code":"unauthorized",…}}`; al superar el límite, `429 rate_limited`.

### Poner el token en el navegador

El panel no tiene pantalla de login: se guarda en `sessionStorage`, que dura lo que la
pestaña. En la consola del navegador, en la página del panel:

```js
sessionStorage.setItem('recall_admin_token', 'TU_TOKEN_AQUI')
```

Recarga. `client.ts` añade la cabecera a todas las peticiones mientras exista. Para
quitarlo, `sessionStorage.removeItem('recall_admin_token')` y recarga. Nunca lo pongas en
`localStorage` ni en el repo: `sessionStorage` se borra al cerrar la pestaña.

## 5. Comprobar el despliegue

```bash
curl -s https://<servicio>.onrender.com/api/health
curl -s https://<servicio>.onrender.com/api/graph | head -c 300     # tras el seed
curl -s -o /dev/null -w '%{http_code}\n' -X POST \
  https://<servicio>.onrender.com/api/commits/cmt_x/revert          # 401
curl -s -o /dev/null -w '%{http_code}\n' -X POST \
  -H "Authorization: Bearer $RECALL_ADMIN_TOKEN" \
  https://<servicio>.onrender.com/api/commits/cmt_x/revert          # 404 (llega a la ruta)
```

## 6. Local con el contenedor

```bash
cd backend
docker build -t recall-api .
docker run -p 8000:8000 -e RECALL_ADMIN_TOKEN=test -v recall-data:/data recall-api
```

El entrypoint ajusta el dueño del disco montado y baja a `recall` (uid 999): el proceso de
la API no corre como root.

## 7. Riesgos

- **Cuota de Gemini gratuita**: `gemini-3.5-flash-lite` tiene límites por minuto y por día.
  Cada `POST /episodes` y `POST /recall` gasta llamadas. El límite por IP no protege de un
  pico global ni de un bucle del panel; con el plan gratuito verás `503 llm_unavailable` o
  `failure_reason: extraction_failed`. Por eso `RECALL_RATE_LIMIT_PER_MIN` no debe quedar en 0.
- **Un solo proceso**: el límite de peticiones vive en memoria. Con varias instancias o
  varios procesos de uvicorn, cada uno cuenta por separado. No escales horizontalmente.
- **Sin multiusuario**: no hay cuentas ni permisos. La memoria es una sola y compartida;
  el token es único y da acceso a todo lo de humano. No es una app multiusuario.
- **SQLite en disco de red**: si el volumen es lento, las escrituras se notan. Un solo
  proceso con WAL es lo que hay; no abras la BD con otro proceso a la vez.
- **MCP**: expone solo `remember`, `recall`, `search_facts`, `fact_history`, `memory_diff`
  y `list_disputes` (ver docs/03). No expone revert, resolver disputas ni cambiar confianza,
  así que el token no le afecta. El MCP va por stdio: no se publica en internet.
- **`RECALL_DEMO=1`**: solo para demos en vivo; deja `POST /api/demo/reset` operativo.

## 8. Si algo falla

- **`unable to open database file`**: el disco no está montado en `/data` o el proceso no
  puede escribir. El entrypoint corrige el dueño; revisa que el mountPath sea `/data`.
- **El panel carga pero todo da error**: `VITE_API_URL` mal o CORS sin el dominio de Vercel.
- **401 en todo**: hay `RECALL_ADMIN_TOKEN` definido y el panel no lo tiene en
  `sessionStorage` (las operaciones de humano fallan; las lecturas no).
- **La BD se resiembra o se pierde**: el disco no es persistente (sin volumen, o montado en
  otra ruta que `RECALL_DB_PATH`).
