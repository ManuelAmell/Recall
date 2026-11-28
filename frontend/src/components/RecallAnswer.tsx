import type { RecallResponse } from "../api/types";
import { IdChip } from "./FactUI";

export function RecallAnswer({ result, onFactSelect }: { result: RecallResponse; onFactSelect?: (id: string) => void }) {
  return <article className="recall-answer" aria-live="polite">
    {result.insufficient_evidence && <strong className="muted">Evidencia insuficiente</strong>}
    <p>{result.answer}</p>
    {result.citations.length > 0 && <>
      <h4>Citas de memoria</h4>
      <ul className="view-list">
        {result.citations.map((citation) => <li key={citation.fact_id} className="fact-metadata">
          {onFactSelect
            ? <button type="button" className="fact-id mono" onClick={() => onFactSelect(citation.fact_id)}>{citation.fact_id}</button>
            : <IdChip id={citation.fact_id} />}
          <span>{citation.supports}</span>
        </li>)}
      </ul>
    </>}
    {result.disputed_mentioned.length > 0 && <p className="fact-status--disputed">
      <strong>Hechos en disputa</strong> {result.disputed_mentioned.map((id) => <IdChip key={id} id={id} />)}
    </p>}
  </article>;
}
