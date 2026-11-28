# Diseño del panel de Recall

El panel tiene **un solo trabajo**: que en 1 minuto de demo (y en la verificación posterior) un jurado *vea* que la memoria es auditable, reversible y resistente a ataques. Cada vista existe para un momento del [guion de demo](docs/07-guion-demo.md).

## 1. Principios

1. **Legible desde la última fila**: se proyecta. Texto base de 16 px, títulos de 24 px o más, contraste AA como mínimo y nada crítico por debajo de 14 px.
2. **El estado se ve de un vistazo**: el estado de un hecho se codifica con color **y** con forma o icono, nunca solo con color.
3. **Nada se borra visualmente**: un hecho reemplazado no desaparece, se atenúa y se tacha. Coherente con el producto.
4. **Una acción peligrosa = una confirmación integrada** (botón que cambia a "Confirmar revert" durante 4 s), nunca un `confirm()` del navegador.
5. **Funciona sin animaciones**: `prefers-reduced-motion` desactiva la física del grafo y deja un layout estático.

## 2. Layout

```
┌──────────────────────────────────────────────────────────────────────────┐
│ RECALL  ● live   commit cmt_…7Q "Ingesta: mudanza"     [Sueño ▶] [Demo] │  barra superior
├───────────────────────────────────────────────┬──────────────────────────┤
│                                               │  PESTAÑAS                │
│                                               │  Detalle | Diff | Disputas│
│              GRAFO EN VIVO                    │                          │
│        (entidades = nodos, hechos = aristas)  │  contenido de la pestaña │
│                                               │                          │
│                                               │                          │
├───────────────────────────────────────────────┴──────────────────────────┤
│ ◀ |──●────●──────●───●────────────●| ▶   as_of: cmt_…  2026-11-28 14:02 │  línea de tiempo
├──────────────────────────────────────────────────────────────────────────┤
│ Exactitud —/25 │ Ataques bloqueados —/8 │ p50 — ms │ Tokens ahorrados — % │  métricas
└──────────────────────────────────────────────────────────────────────────┘
  (el panel muestra solo valores medidos; "—" = no medido)
```

- Escritorio (≥ 1280 px): grafo 65 % y panel lateral 35 %.
- Menos de 900 px: el panel lateral pasa debajo del grafo y la línea de tiempo ocupa todo el ancho. No es prioridad, pero no debe romperse.

## 3. Vistas

### 3.1 Grafo en vivo
- **Nodos** = entidades, con forma por tipo: persona ●, organización ■, lugar ▲, proyecto ◆ y otro ⬢. La etiqueta es el nombre canónico.
- **Aristas** = hechos con un objeto que es una entidad. Los hechos con valor literal (fechas, emails) se muestran como "chips" al seleccionar el nodo.
- El estilo de la arista depende del estado del hecho (tabla en §4).
- Al hacer clic en un nodo se abre **Detalle** con sus hechos agrupados por predicado y en orden temporal.
- Al llegar un commit nuevo (polling cada 2 s), las aristas cambiadas laten 1,5 s. Con *reduced motion*, solo se marcan.
- Librería: `react-force-graph-2d`. Si va lento con más de 500 nodos, se filtran los hechos `archived` por defecto.

### 3.2 Línea de tiempo ("viaje en el tiempo")
- Un deslizador con **un punto por commit**, coloreado por `kind`: ingest (neutro), sleep (violeta), revert (azul) y resolve (verde).
- Al arrastrar, el grafo se redibuja con `GET /api/graph?as_of_commit=…`, con un *debounce* de 150 ms.
- Interruptor **"Tiempo del mundo"**: cambia el deslizador a fechas y usa `valid_at` en lugar de `as_of_commit`. Responde "¿qué era cierto en marzo?".
- Con el deslizador fuera de HEAD aparece una banda ámbar fija: **"Viendo el pasado — cmt_… · Volver al presente"**.

### 3.3 Diff de commits
- Selector "desde → hasta" (por defecto: commit anterior → seleccionado).
- Una fila por hecho tocado:
  - `+` verde: hecho creado
  - `−` rojo y tachado: hecho cerrado o archivado (muestra `valid_to`)
  - `!` ámbar: en disputa (muestra con quién compite)
  - `⊘` gris: rechazado (muestra `status_reason`, p. ej. `injection_suspected`)
- Cada fila muestra la fuente (icono y etiqueta) y la confianza efectiva.
- Botón **Revertir este commit**, que pasa a "Confirmar revert" al primer clic. Si hay conflicto, se muestra la lista de commits posteriores que lo bloquean.

### 3.4 Bandeja de disputas
- Tarjetas lado a lado: **hecho confiable (activo)** frente a **hecho en disputa**, con fuente, trust, confianza del LLM, cita textual del episodio y fecha.
- Acciones exclusivas de humanos: **Mantener actual**, **Aceptar nuevo** y **Rechazar ambos**. Cada una crea un commit `kind='resolve'`.
- Un contador en la pestaña muestra el número de disputas abiertas. Es el gancho visual del ataque en la demo.

### 3.5 Métricas
- Cuatro tiles: **exactitud** del benchmark, **tasa de ataques bloqueados**, **latencia p50/p95** de `recall` y **% de tokens ahorrados** frente al contexto completo.
- Los tiles se alimentan de `GET /api/metrics`. Si un valor no existe todavía, se muestra "—" y "no medido". **Nunca hay cifras de relleno.**

### 3.6 Modo demo
- El botón **[Demo]** abre un panel pequeño con los pasos del guion (cargar semilla, enviar el episodio de mudanza, lanzar el ataque, ejecutar el sueño, revertir). Cada botón llama al endpoint correspondiente.
- Atajos de teclado: `1`–`5` para los pasos, `←`/`→` para moverse por los commits y `Esc` para volver al presente.

## 4. Sistema visual

### Estados de un hecho

| Estado | Color (token) | Arista | Icono |
|---|---|---|---|
| `active` | `--c-active` (verde azulado) | continua, 2 px | ● |
| `superseded` | `--c-muted` (gris) | discontinua, 40 % de opacidad | ⟶ tachado |
| `disputed` | `--c-disputed` (ámbar) | punteada, 2 px, con halo | ! |
| `rejected` | `--c-rejected` (rojo apagado) | oculta por defecto, visible con el filtro | ⊘ |
| `archived` | `--c-muted` | oculta por defecto | ⌂ |

### Tokens (tema claro y oscuro)

```css
:root {
  --bg: #f7f7f5;  --surface: #ffffff;  --text: #1b1b1f;  --text-dim: #5b5b66;
  --border: #e2e2e6;
  --c-active: #0f8a7e;  --c-disputed: #b7791f;  --c-rejected: #b4443c;
  --c-muted: #8a8a94;   --c-revert: #2f6fd6;    --c-sleep: #7a5af5;
  --radius: 10px;  --space: 8px;
  --font: "Inter", system-ui, sans-serif;  --mono: "JetBrains Mono", ui-monospace, monospace;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #111114; --surface: #1a1a1f; --text: #ececf1; --text-dim: #a0a0ab; --border: #2c2c34;
    --c-active: #2bb5a6; --c-disputed: #e0a43c; --c-rejected: #e0695f;
    --c-muted: #6e6e78; --c-revert: #6a9cf0; --c-sleep: #a28cff;
  }
}
```

**Para el proyector se recomienda el tema oscuro**: en los proyectores lavados, el ámbar y el verde azulado se distinguen mejor sobre fondo oscuro. Hay que comprobarlo en el ensayo con el proyector real.

### Tipografía
- UI en Inter. IDs, hashes y JSON en JetBrains Mono.
- Los IDs se muestran recortados (`fct_…9QK`) y completos en un tooltip, con copia al hacer clic.

## 5. Estados de la interfaz

| Situación | Qué se ve |
|---|---|
| Base vacía | Grafo vacío con el botón "Cargar datos de demo" |
| Cargando | Esqueletos en el panel lateral. El grafo mantiene el último estado |
| Backend caído | Banda roja "Sin conexión con el backend — reintentando" y datos congelados (no se vacía la pantalla) |
| Modo replay/offline | Insignia gris "offline · replay" en la barra superior (transparencia con el jurado) |
| Revert con conflicto | Fila en ámbar con la lista de commits que lo bloquean |

## 6. Componentes (frontend/src/components)

`TopBar`, `GraphView`, `NodeDetail`, `TimelineSlider`, `DiffView`, `DiffRow`, `DisputeInbox`, `DisputeCard`, `MetricTiles`, `DemoPanel`, `StatusBadge`, `SourceBadge`, `IdChip`, `ConfirmButton`.

Hooks (`frontend/src/hooks`): `usePolling(since)`, `useGraph(asOf | validAt)`, `useDiff(from, to)`, `useDisputes()`, `useMetrics()`.

## 7. Fuera de alcance del panel (3 h 20 min)

Edición manual de hechos, búsqueda avanzada, gestión de ramas (P1), autenticación y responsive móvil cuidado.
