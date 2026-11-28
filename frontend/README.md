# Panel de Recall

Vite, React, TypeScript estricto y `react-force-graph-2d`. Node.js 22.12+ y npm.

```sh
npm ci
npm run dev
```

Abre la dirección que imprime Vite. En Windows, usa `npm.cmd` si PowerShell bloquea `npm.ps1`.

- **API real.** Por defecto Vite envía `/api` a `http://127.0.0.1:8000`. Arranca el backend con `uv run recall-api` desde `backend/`. Usa `RECALL_API_TARGET` para cambiar el destino del proxy o `VITE_API_URL` para indicar la URL del prefijo API directamente.
- **Datos simulados.** Abre `/?mode=mock` o pulsa **Ver datos simulados**. El estado vive en la pestaña y se reconstruye al recargar. El panel lo identifica como simulación. Los pasos de Demo cubren carga de semilla, mudanza, disputa y consulta del guion.
- **Conexión y demo.** El panel consulta `/events` cada dos segundos y conserva los últimos datos si cae el backend. Con versiones anteriores de la API, usa el HEAD de `/health` como respaldo y muestra un mensaje si falta una ruta. Restaurar la semilla requiere activar `RECALL_DEMO=1` y contar con la base de demo. Las consultas reales requieren un proveedor LLM configurado o fixtures de replay.
- **Atajos.** `1`–`5` accionan la demo cuando el panel está abierto. Las flechas navegan entre commits y Escape vuelve al presente.

Comprueba con `npm run typecheck`, `npm run lint` y `npm run build`.

El contrato de datos vive en [docs/03-api-mcp.md](../docs/03-api-mcp.md) y el diseño de la interfaz en [DESIGN.md](../DESIGN.md).