import { errorText } from "../api/client";
import { useState } from "react";
import type { Commit, DiffResponse } from "../api/types";
import { ConfirmButton } from "../components/ConfirmButton";
import { asFactStatus, formatScore, IdChip, originLabels, StatusBadge } from "../components/FactUI";

interface DiffViewProps {
  commits: Commit[];
  diff: DiffResponse | null;
  from: string;
  to: string;
  onRangeChange: (from: string, to: string) => void;
  onRevert: (id: string) => Promise<unknown>;
  busy?: boolean;
  error?: string;
  blockingCommits?: string[];
}

const changeLabels: Record<string, string> = {
  create: "Creado",
  supersede: "Reemplazado",
  dispute: "En disputa",
  reject: "Rechazado",
  archive: "Archivado",
  promote: "Promovido",
  update: "Actualizado",
  merge: "Fusionado",
  restore: "Restaurado",
  resolve: "Resuelto",
};

function DiffRow({ change }: { change: DiffResponse["changes"][number] }) {
  const status = asFactStatus(change.after?.status);
  const previous = asFactStatus(change.before?.status);
  const validTo = change.after?.valid_to;
  const conflictsWith = change.after?.conflicts_with;
  const reason = change.after?.status_reason;
  const score = change.after?.confidence ?? change.before?.confidence;
  const removed = status === "superseded" || status === "archived";
  const symbol = status === "disputed" ? "!" : status === "rejected" ? "⊘" : removed ? "−" : change.before === null ? "+" : "↻";

  return (
    <li className={`diff-row diff-row--${status ?? "unknown"}`}>
      <span className="diff-symbol" aria-hidden="true">{symbol}</span>
      <div>
        <div className="fact-metadata"><IdChip id={change.fact_id} />{status ? <StatusBadge status={status} /> : <span>{changeLabels[change.op] ?? change.op}</span>}</div>
        <p className={removed ? "fact-removed" : undefined}>{change.statement || "Hecho registrado"}</p>
        <div className="fact-metadata muted">
          {change.source && <span>{originLabels[change.source.origin] ?? change.source.origin} · {change.source.label}</span>}
          {typeof score === "number" && <span>Confianza {formatScore(score)}</span>}
          {previous && status !== previous && <span>Antes <StatusBadge status={previous} /></span>}
          {typeof validTo === "string" && <span>Vigente hasta <time dateTime={validTo}>{validTo.slice(0, 10)}</time></span>}
          {typeof conflictsWith === "string" && <span>Compite con <IdChip id={conflictsWith} /></span>}
          {typeof reason === "string" && <code title={reason}>{reason === "injection_suspected" ? "Posible inyección" : reason}</code>}
        </div>
      </div>
    </li>
  );
}

export function DiffView({ commits, diff, from, to, onRangeChange, onRevert, busy, error, blockingCommits }: DiffViewProps) {
  const [revertState, setRevertState] = useState<{ id: string; error?: string; blockers?: string[]; done?: boolean } | null>(null);
  const target = to || commits[0]?.id;
  const currentRevert = revertState?.id === target ? revertState : null;
  const blockers = blockingCommits ?? currentRevert?.blockers ?? [];
  const endIndex = commits.findIndex((commit) => commit.id === target);
  const starts = commits.slice(endIndex + 1);
  const startIsKnown = !from || starts.some((commit) => commit.id === from);

  async function revert(id: string) {
    setRevertState(null);
    try {
      await onRevert(id);
      setRevertState({ id, done: true });
    } catch (failure) {
      const details = failure && typeof failure === "object" && "details" in failure ? failure.details : null;
      const blocking = details && typeof details === "object" && "blocking_commits" in details ? details.blocking_commits : null;
      setRevertState({
        id,
        error: errorText(failure),
        blockers: Array.isArray(blocking) ? blocking.filter((commit): commit is string => typeof commit === "string") : [],
      });
    }
  }

  return (
    <section className="recall-view" aria-label="Cambios entre commits">
      <div className="diff-range">
        <label>Desde
          <select value={from} onChange={(event) => onRangeChange(event.target.value, to)} disabled={!commits.length}>
            <option value="">Inicio</option>
            {!startIsKnown && <option value={from}>{from}</option>}
            {starts.map((commit) => <option key={commit.id} value={commit.id}>{commit.message}</option>)}
          </select>
        </label>
        <label>Hasta
          <select value={to} onChange={(event) => {
            const destination = commits.find((commit) => commit.id === event.target.value) ?? commits[0];
            onRangeChange(destination?.parent_id ?? "", event.target.value);
          }} disabled={!commits.length}>
            <option value="">Último commit</option>
            {to && !commits.some((commit) => commit.id === to) && <option value={to}>{to}</option>}
            {commits.map((commit) => <option key={commit.id} value={commit.id}>{commit.message}</option>)}
          </select>
        </label>
      </div>
      {busy && <p className="muted" role="status">Cargando cambios…</p>}
      {(error || currentRevert?.error) && <div className="view-notice view-notice--error" role="alert">{error || currentRevert?.error}
        {blockers.length > 0 && <p>Commits que bloquean el revert {blockers.map((id) => <IdChip key={id} id={id} />)}</p>}
      </div>}
      {currentRevert?.done && <p className="view-notice" role="status">Se registró el commit de revert.</p>}
      {!busy && !diff && !error && <p className="muted">{commits.length ? "Selecciona un rango para ver los cambios." : "Aún no hay commits."}</p>}
      {diff?.changes.length === 0 && <p className="muted">Este rango no registra cambios en los hechos.</p>}
      {diff && diff.changes.length > 0 && <ul className="view-list">{diff.changes.map((change) => <DiffRow key={change.fact_id} change={change} />)}</ul>}
      {target && <div className="view-actions">
        <ConfirmButton key={target} label="Revertir este commit" confirmLabel="Confirmar revert" pendingLabel="Revirtiendo…" onConfirm={() => revert(target)} disabled={currentRevert?.done} />
        <IdChip id={target} />
      </div>}
    </section>
  );
}
