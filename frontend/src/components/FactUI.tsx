import { useEffect, useRef, useState } from "react";
import type { FactDetail, FactStatus } from "../api/types";

export const factStatuses = {
  active: { label: "Vigente", symbol: "●" },
  superseded: { label: "Reemplazado", symbol: "⇢" },
  disputed: { label: "En disputa", symbol: "!" },
  rejected: { label: "Rechazado", symbol: "⊘" },
  archived: { label: "Archivado", symbol: "⌂" },
} satisfies Record<FactStatus, { label: string; symbol: string }>;

export const originLabels: Record<string, string> = {
  system: "Sistema",
  user_said: "Usuario",
  agent_inference: "Inferencia del agente",
  document: "Documento",
  tool_output: "Herramienta",
  web: "Web",
  unknown: "Origen desconocido",
};

export function asFactStatus(value: unknown): FactStatus | null {
  return typeof value === "string" && Object.hasOwn(factStatuses, value)
    ? (value as FactStatus)
    : null;
}

export function StatusBadge({ status }: { status: FactStatus }) {
  const { symbol, label } = factStatuses[status];
  return <span className={`fact-status fact-status--${status}`}><span aria-hidden="true">{symbol}</span> {label}</span>;
}

export function IdChip({ id }: { id: string }) {
  const [copied, setCopied] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const shortId = id.length > 16 ? `${id.slice(0, 4)}…${id.slice(-7)}` : id;

  async function copy() {
    try {
      await navigator.clipboard.writeText(id);
      setCopied(true);
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  }

  return <button type="button" className="fact-id mono" title={id} aria-label={copied ? "ID copiado" : `Copiar ${id}`} onClick={() => void copy()}>{copied ? "Copiado" : shortId}</button>;
}

export function formatScore(score: number) {
  return new Intl.NumberFormat("es-CO", { style: "percent", maximumFractionDigits: 1 }).format(score);
}

export function FactDetailCard({ detail, formatDate, shortId }: {
  detail: FactDetail;
  formatDate: (value: string) => string;
  shortId: (value?: string | null) => string;
}) {
  return <div className="fact-detail">
    <h2>Hecho citado</h2>
    <code>{detail.fact.id}</code>
    <p>{detail.fact.statement}</p>
    <blockquote>{detail.fact.evidence_quote}</blockquote>
    <small>{detail.fact.source.label} · {formatDate(detail.fact.recorded_at)}</small>
    {detail.sources.length > 1 && <small>Fuentes: {detail.sources.map((s) => s.label).join(", ")}</small>}
    {detail.ops.length > 0 && <small>Historial: {detail.ops.map((op) => `${op.op} (${shortId(op.commit_id)})`).join(" → ")}</small>}
  </div>;
}
