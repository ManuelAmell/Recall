# frontend

Panel de Recall: Vite + React + TypeScript (`strict`) + `react-force-graph-2d`. El diseño completo está en [DESIGN.md](../DESIGN.md).

```
src/
├── api/          cliente HTTP y types.ts (reflejo de los modelos Pydantic, docs/03-api-mcp.md §3)
├── components/   TopBar, GraphView, TimelineSlider, DiffView, DisputeInbox, MetricTiles, DemoPanel…
├── views/        Dashboard (layout principal)
├── hooks/        usePolling, useGraph, useDiff, useDisputes, useMetrics
└── styles/       tokens.css (claro/oscuro), base.css
```

- Backend por defecto: `http://localhost:8000/api` (variable `VITE_API_URL`).
- Hasta las 12:30 se trabaja con mocks en `src/api/mocks/` generados desde el contrato.
- Scripts objetivo de `package.json`: `dev`, `build`, `lint` y `typecheck`.
