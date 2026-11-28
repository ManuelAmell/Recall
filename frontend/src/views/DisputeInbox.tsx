import { errorText } from "../api/client";
import { useRef, useState } from "react";
import { ConfirmButton } from "../components/ConfirmButton";
import type { Dispute, DisputeAction, Fact } from "../api/types";
import { formatScore, IdChip, originLabels, StatusBadge } from "../components/FactUI";

const actions: ReadonlyArray<{ id: DisputeAction; label: string }> = [
  { id: "keep_current", label: "Mantener actual" },
  { id: "accept_new", label: "Aceptar nuevo" },
];

function DisputeCard({ fact, heading }: { fact: Fact | null; heading: string }) {
  return <div className="dispute-card">
    <h3>{heading}</h3>
    {fact ? <>
      <StatusBadge status={fact.status} />
      <p>{fact.statement}</p>
      {fact.evidence_quote && <blockquote>{fact.evidence_quote}</blockquote>}
      <dl>
        <dt>Fuente</dt><dd>{fact.source.label} · {originLabels[fact.source.origin] ?? fact.source.origin}</dd>
        <dt>Confianza de la fuente</dt><dd>{formatScore(fact.source.trust)}</dd>
        <dt>Confianza de extracción</dt><dd>{formatScore(fact.llm_confidence)}</dd>
        <dt>Confianza efectiva</dt><dd>{formatScore(fact.confidence)}</dd>
        <dt>Fecha de registro</dt><dd><time dateTime={fact.recorded_at}>{fact.recorded_at.slice(0, 10)}</time></dd>
      </dl>
      <IdChip id={fact.id} />
    </> : <p className="muted">No hay un hecho vigente en conflicto.</p>}
  </div>;
}

interface DisputeInboxProps {
  disputes: Dispute[];
  onResolve: (id: string, action: DisputeAction, note?: string) => Promise<unknown>;
}

function DisputeItem({ dispute, onResolve }: { dispute: Dispute; onResolve: DisputeInboxProps["onResolve"] }) {
  const [note, setNote] = useState("");
  const [pending, setPending] = useState<DisputeAction | null>(null);
  const [error, setError] = useState("");
  const resolving = useRef(false);

  async function resolve(action: DisputeAction) {
    if (resolving.current) return;
    resolving.current = true;
    setPending(action);
    setError("");
    try {
      await onResolve(dispute.disputed.id, action, note.trim() || undefined);
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      resolving.current = false;
      setPending(null);
    }
  }

  return <li className="dispute-item">
    <div className="fact-metadata">
      <strong>{dispute.reason === "low_confidence" ? "Confianza insuficiente" : "Conflicto con un hecho confiable"}</strong>
      <span className="muted">Fuentes adicionales {dispute.corroborations}</span>
    </div>
    <div className="dispute-pair">
      <DisputeCard heading="Hecho actual" fact={dispute.current} />
      <DisputeCard heading="Hecho en disputa" fact={dispute.disputed} />
    </div>
    <label className="view-field">Nota de resolución (opcional)
      <input value={note} maxLength={500} onChange={(event) => setNote(event.target.value)} />
    </label>
    <div className="view-actions">
      {actions.map((action) => <button key={action.id}
        type="button" className="button" disabled={pending !== null}
        onClick={() => void resolve(action.id)}>{pending === action.id ? "Resolviendo…" : action.label}</button>)}
      {dispute.current && <ConfirmButton label="Rechazar ambos" confirmLabel="Confirmar rechazo" pendingLabel="Resolviendo…"
        disabled={pending !== null} onConfirm={() => resolve("reject_both")} />}
    </div>
    {error && <p className="view-notice view-notice--error" role="alert">{error}</p>}
  </li>;
}

export function DisputeInbox({ disputes, onResolve }: DisputeInboxProps) {
  return <section className="recall-view" aria-label="Bandeja de disputas">
    {disputes.length ? <ul className="view-list">{disputes.map((dispute) =>
      <DisputeItem key={dispute.disputed.id} dispute={dispute} onResolve={onResolve} />)}</ul> : <p className="muted">No hay disputas abiertas.</p>}
  </section>;
}
