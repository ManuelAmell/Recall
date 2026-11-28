import type { FactStatus, GraphResponse } from "../api/types";
import { formatScore, IdChip, StatusBadge } from "../components/FactUI";

interface NodeDetailProps {
  graph: GraphResponse | null;
  selectedId: string | null;
  showHidden?: boolean;
}

interface LinkedFact {
  id: string;
  predicate: string;
  value: string;
  status: FactStatus;
  confidence?: number;
}

export function NodeDetail({ graph, selectedId, showHidden = false }: NodeDetailProps) {
  const node = graph?.nodes.find((item) => item.id === selectedId);
  if (!graph || !node) return <p className="muted">Selecciona una entidad en el grafo para revisar sus hechos.</p>;

  const labels = new Map(graph.nodes.map((item) => [item.id, item.label]));
  const visible = (status: FactStatus) => showHidden || (status !== "archived" && status !== "rejected");
  const facts: LinkedFact[] = graph.edges.filter((edge) => visible(edge.status) && (edge.source === node.id || edge.target === node.id))
    .map((edge) => ({
      id: edge.id, predicate: edge.predicate,
      value: edge.source === node.id ? labels.get(edge.target) ?? edge.target : `← ${labels.get(edge.source) ?? edge.source}`,
      status: edge.status, confidence: edge.confidence,
    }));
  for (const literal of graph.literals) {
    if (literal.entity_id === node.id && visible(literal.status)) facts.push({
      id: literal.fact_id, predicate: literal.predicate, value: literal.value, status: literal.status,
    });
  }

  const byPredicate = new Map<string, LinkedFact[]>();
  for (const fact of facts) {
    const group = byPredicate.get(fact.predicate) ?? [];
    group.push(fact);
    byPredicate.set(fact.predicate, group);
  }

  return <section className="recall-view" aria-label={`Hechos de ${node.label}`}>
    <div className="fact-metadata"><h3>{node.label}</h3><IdChip id={node.id} /></div>
    {!facts.length && <p className="muted">Esta entidad aún no tiene hechos en el grafo.</p>}
    {[...byPredicate].sort(([left], [right]) => left.localeCompare(right)).map(([predicate, group]) =>
      <div className="node-fact-group" key={predicate}>
        <h4>{predicate.replaceAll("_", " ")}</h4>
        <ul className="view-list">
          {group.map((fact) => <li key={fact.id} className="node-fact">
            <span className={fact.status === "superseded" || fact.status === "archived" ? "fact-removed" : undefined}>{fact.value}</span>
            <div className="fact-metadata"><StatusBadge status={fact.status} />
              {typeof fact.confidence === "number" && <span className="muted">{formatScore(fact.confidence)}</span>}
              <IdChip id={fact.id} />
            </div>
          </li>)}
        </ul>
      </div>
    )}
  </section>;
}
