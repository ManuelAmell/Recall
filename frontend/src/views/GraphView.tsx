import { useEffect, useMemo, useRef, useState } from "react";
import ForceGraph2D from "react-force-graph-2d";
import type { ForceGraphMethods } from "react-force-graph-2d";
import type { EntityType, FactStatus, GraphEdge, GraphNode, GraphResponse } from "../api/types";
import { StatusBadge } from "../components/FactUI";

const nodeStyles: Record<EntityType, { symbol: string; color: string; label: string }> = {
  person: { symbol: "●", color: "#5edac9", label: "Persona" },
  org: { symbol: "■", color: "#98adff", label: "Organización" },
  place: { symbol: "▲", color: "#efb96a", label: "Lugar" },
  project: { symbol: "◆", color: "#c496ff", label: "Proyecto" },
  thing: { symbol: "⬢", color: "#9cb0bd", label: "Objeto" },
  concept: { symbol: "⬢", color: "#9cb0bd", label: "Concepto" },
};

const edgeStyles: Record<FactStatus, { color: string; dash: number[]; width: number }> = {
  active: { color: "#2bb5a6", dash: [], width: 2 },
  superseded: { color: "rgba(170,170,190,0.4)", dash: [5, 4], width: 2 },
  disputed: { color: "#e0a43c", dash: [1, 4], width: 3 },
  rejected: { color: "#e0695f", dash: [2, 6], width: 2 },
  archived: { color: "#6e6e78", dash: [6, 6], width: 1 },
};

interface CanvasNode extends GraphNode {
  x?: number;
  y?: number;
  fx?: number;
  fy?: number;
}

function drawNode(node: CanvasNode, ctx: CanvasRenderingContext2D, scale: number, selectedId: string | null) {
  if (node.x === undefined || node.y === undefined) return;
  const style = nodeStyles[node.type] ?? nodeStyles.thing;
  const selected = node.id === selectedId;
  const inverse = 1 / scale;

  ctx.save();
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.font = `700 ${(selected ? 25 : 21) * inverse}px system-ui`;
  ctx.fillStyle = style.color;
  ctx.fillText(style.symbol, node.x, node.y);
  ctx.font = `600 ${15 * inverse}px system-ui`;
  ctx.lineWidth = 4 * inverse;
  ctx.strokeStyle = "#111114";
  ctx.fillStyle = "#ececf1";
  const labelY = node.y + 23 * inverse;
  ctx.strokeText(node.label, node.x, labelY);
  ctx.fillText(node.label, node.x, labelY);
  ctx.restore();
}

function selectMotion(setReducedMotion: (value: boolean) => void) {
  const media = window.matchMedia("(prefers-reduced-motion: reduce)");
  const sync = () => setReducedMotion(media.matches);
  sync();
  media.addEventListener("change", sync);
  return () => media.removeEventListener("change", sync);
}

interface GraphViewProps {
  graph: GraphResponse | null;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onLoadDemo?: () => void;
  onShowHiddenChange?: (show: boolean) => void;
}

export function GraphView({ graph, selectedId, onSelect, onLoadDemo, onShowHiddenChange }: GraphViewProps) {
  const container = useRef<HTMLDivElement>(null);
  const renderer = useRef<ForceGraphMethods<CanvasNode, GraphEdge> | undefined>(undefined);
  const [width, setWidth] = useState(560);
  const [reducedMotion, setReducedMotion] = useState(() => window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const [showHidden, setShowHidden] = useState(false);
  const [changedIds, setChangedIds] = useState(() => new Set<string>());
  const priorEdges = useRef<Map<string, string> | null>(null);
  const height = width < 550 ? 360 : 460;

  useEffect(() => selectMotion(setReducedMotion), []);
  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(1, Math.floor(entry.contentRect.width))));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  // El motor modifica posiciones y referencias de aristas en su propia copia.
  const data = useMemo(() => {
    const nodes = (graph?.nodes ?? []).map((node, index, all): CanvasNode => {
      if (!reducedMotion) return { ...node };
      const angle = (2 * Math.PI * index) / all.length;
      const radius = all.length <= 1 ? 0 : Math.max(64, all.length * 15);
      return { ...node, x: radius * Math.cos(angle), y: radius * Math.sin(angle), fx: radius * Math.cos(angle), fy: radius * Math.sin(angle) };
    });
    const ids = new Set(nodes.map((node) => node.id));
    const links = (graph?.edges ?? []).filter((edge) =>
      ids.has(edge.source) && ids.has(edge.target) && (showHidden || !["archived", "rejected"].includes(edge.status))
    ).map((edge) => ({ ...edge }));
    return { nodes, links };
  }, [graph, reducedMotion, showHidden]);

  useEffect(() => {
    if (!graph) return;
    const next = new Map(graph.edges.map((edge) => [edge.id, `${edge.status}:${edge.confidence}`]));
    const previous = priorEdges.current;
    priorEdges.current = next;
    const changed = new Set(previous
      ? [...next].filter(([id, state]) => state !== previous.get(id)).map(([id]) => id)
      : []);
    const frame = window.requestAnimationFrame(() => setChangedIds(changed));
    const reset = window.setTimeout(() => setChangedIds(new Set()), 1500);
    return () => {
      window.cancelAnimationFrame(frame);
      window.clearTimeout(reset);
    };
  }, [graph]);

  useEffect(() => {
    if (!reducedMotion || data.nodes.length === 0) return;
    const frame = window.requestAnimationFrame(() => renderer.current?.zoomToFit(0, 48));
    return () => window.cancelAnimationFrame(frame);
  }, [data, reducedMotion, width]);

  return <section className="recall-view graph-view" aria-label="Grafo de memoria">
    <div className="graph-controls">
      <label>Entidad
        <select value={selectedId ?? ""} onChange={(event) => onSelect(event.target.value || null)} disabled={!data.nodes.length}>
          <option value="">Seleccionar</option>
          {data.nodes.map((node) => <option key={node.id} value={node.id}>{node.label} · {nodeStyles[node.type]?.label}</option>)}
        </select>
      </label>
      <label className="graph-filter"><input type="checkbox" checked={showHidden} onChange={(event) => {
        setShowHidden(event.target.checked);
        onShowHiddenChange?.(event.target.checked);
      }} /> Mostrar archivados y rechazados</label>
    </div>
    <div className="graph-stage" ref={container}>
      {data.nodes.length > 0 ? <ForceGraph2D<CanvasNode, GraphEdge>
        ref={renderer} width={width} height={height} graphData={data} minZoom={0.2} maxZoom={8}
        cooldownTicks={reducedMotion ? 0 : 80}
        enableNodeDrag={!reducedMotion}
        nodeCanvasObject={(node, ctx, scale) => drawNode(node, ctx, scale, selectedId)}
        nodePointerAreaPaint={(node, color, ctx, scale) => {
          ctx.fillStyle = color;
          ctx.beginPath();
          ctx.arc(node.x ?? 0, node.y ?? 0, 13 / scale, 0, Math.PI * 2);
          ctx.fill();
        }}
        linkColor={(edge) => edgeStyles[edge.status]?.color ?? edgeStyles.archived.color}
        linkLineDash={(edge) => edgeStyles[edge.status]?.dash ?? []}
        linkWidth={(edge) => (edgeStyles[edge.status]?.width ?? 1) + (changedIds.has(edge.id) ? 2 : 0)}
        linkDirectionalParticles={(edge) => !reducedMotion && changedIds.has(edge.id) ? 2 : 0}
        linkDirectionalParticleWidth={2}
        onNodeClick={(node) => onSelect(node.id)}
        onLinkClick={(edge) => onSelect(typeof edge.source === "string" ? edge.source : (edge.source as CanvasNode).id)}
        onBackgroundClick={() => onSelect(null)}
        onEngineStop={() => { if (!reducedMotion) renderer.current?.zoomToFit(250, 48); }}
      /> : <div className="graph-empty">
        <h3>{graph ? "La memoria está vacía" : "Grafo pendiente"}</h3>
        <p className="muted">{graph ? "Añade un episodio para ver sus entidades y hechos." : "Esperando los datos del grafo."}</p>
        {graph && onLoadDemo && <button type="button" className="button button-primary" onClick={onLoadDemo}>Cargar datos de demo</button>}
      </div>}
    </div>
    <div className="graph-legend" aria-label="Estados de los hechos">
      {(["active", "superseded", "disputed", ...(showHidden ? ["archived", "rejected"] : [])] as FactStatus[])
        .map((status) => <StatusBadge key={status} status={status} />)}
    </div>
  </section>;
}
