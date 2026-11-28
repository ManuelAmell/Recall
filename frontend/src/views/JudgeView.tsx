import { errorText } from "../api/client";
import { useState } from "react";
import type { FormEvent } from "react";
import type { EpisodeInput, Origin, RecallInput, RecallResponse, RememberResponse } from "../api/types";
import { IdChip, originLabels, StatusBadge } from "../components/FactUI";
import { RecallAnswer } from "../components/RecallAnswer";

const origins: Origin[] = ["user_said", "document", "web", "tool_output", "agent_inference", "unknown"];

export interface JudgeViewProps {
  onRemember: (input: EpisodeInput) => Promise<RememberResponse>;
  onReingest?: (episodeId: string) => Promise<RememberResponse>;
  onRecall: (input: RecallInput) => Promise<RecallResponse>;
  onFactSelect?: (id: string) => void;
}

export function JudgeView({ onRemember, onReingest, onRecall, onFactSelect }: JudgeViewProps) {
  const [content, setContent] = useState("");
  const [origin, setOrigin] = useState<Origin>("user_said");
  const [sourceLabel, setSourceLabel] = useState("");
  const [occurredAt, setOccurredAt] = useState("");
  const [question, setQuestion] = useState("");
  const [validAt, setValidAt] = useState("");
  const [episode, setEpisode] = useState<RememberResponse | null>(null);
  const [answer, setAnswer] = useState<RecallResponse | null>(null);
  const [pending, setPending] = useState<"episode" | "reingest" | "question" | null>(null);
  const [episodeError, setEpisodeError] = useState("");
  const [questionError, setQuestionError] = useState("");

  async function remember(event: FormEvent) {
    event.preventDefault();
    if (pending || !content.trim()) return;
    setPending("episode");
    setEpisode(null);
    setEpisodeError("");
    try {
      setEpisode(await onRemember({
        content, origin, source_label: sourceLabel.trim() || undefined,
        occurred_at: occurredAt ? `${occurredAt}T00:00:00Z` : undefined,
      }));
      setContent("");
    } catch (failure) {
      setEpisodeError(errorText(failure));
    } finally {
      setPending(null);
    }
  }

  async function reingest(episodeId: string) {
    if (pending || !onReingest) return;
    setPending("reingest");
    setEpisodeError("");
    try {
      setEpisode(await onReingest(episodeId));
    } catch (failure) {
      setEpisodeError(errorText(failure));
    } finally {
      setPending(null);
    }
  }

  async function recall(event: FormEvent) {
    event.preventDefault();
    if (pending || !question.trim()) return;
    setPending("question");
    setAnswer(null);
    setQuestionError("");
    try {
      setAnswer(await onRecall({ question: question.trim(), valid_at: validAt || undefined }));
    } catch (failure) {
      setQuestionError(errorText(failure));
    } finally {
      setPending(null);
    }
  }

  return <section className="recall-view judge-view" aria-label="Modo jurado">
    <div>
      <h3>Añadir episodio</h3>
      <form className="view-form" onSubmit={(event) => void remember(event)}>
        <label>Texto del episodio<textarea rows={4} required maxLength={20000} value={content} onChange={(event) => setContent(event.target.value)} /></label>
        <label>Origen<select value={origin} onChange={(event) => setOrigin(event.target.value as Origin)}>
          {origins.map((option) => <option key={option} value={option}>{originLabels[option]}</option>)}
        </select></label>
        <label>Etiqueta de la fuente (opcional)<input maxLength={200} value={sourceLabel} onChange={(event) => setSourceLabel(event.target.value)} /></label>
        <label>Fecha del episodio (opcional)<input type="date" value={occurredAt} onChange={(event) => setOccurredAt(event.target.value)} /></label>
        <button className="button button-primary" disabled={pending !== null || !content.trim()}>{pending === "episode" ? "Guardando…" : "Guardar episodio"}</button>
      </form>
      {episodeError && <p className="view-notice view-notice--error" role="alert">{episodeError}</p>}
      {episode && <article className="view-notice" aria-live="polite">
        <p>{episode.duplicate ? "Este episodio ya estaba registrado." : "Episodio registrado."} <IdChip id={episode.commit_id} /></p>
        {episode.failure_reason && <p className="view-notice view-notice--warn" role="status">
          {episode.failure_reason === "extraction_failed"
            ? "Aviso: el episodio se guardó, pero falló la extracción de hechos (extraction_failed)."
            : `Aviso: el episodio se guardó con observación (${episode.failure_reason}).`}
        </p>}
        {episode.failure_reason === "extraction_failed" && onReingest && <div className="view-actions">
          <button type="button" className="button" disabled={pending !== null} onClick={() => void reingest(episode.episode_id)}>
            {pending === "reingest" ? "Reprocesando…" : "Reprocesar extracción"}
          </button>
        </div>}
        {episode.injection_suspected && <p className="fact-status--rejected">Posible inyección detectada</p>}
        {episode.facts.length > 0 ? <ul className="view-list">{episode.facts.map((fact) =>
          <li className="episode-fact" key={fact.id}><StatusBadge status={fact.status} /> {fact.statement}</li>)}</ul>
          : !episode.failure_reason && <p className="muted">Este commit no contiene cambios en los hechos.</p>}
      </article>}
    </div>
    <div>
      <h3>Preguntar a la memoria</h3>
      <form className="view-form" onSubmit={(event) => void recall(event)}>
        <label>Pregunta<textarea rows={2} required value={question} onChange={(event) => setQuestion(event.target.value)} /></label>
        <label>Vigencia consultada (opcional)<input type="date" value={validAt} onChange={(event) => setValidAt(event.target.value)} /></label>
        <button className="button button-primary" disabled={pending !== null || !question.trim()}>{pending === "question" ? "Consultando…" : "Preguntar"}</button>
      </form>
      {questionError && <p className="view-notice view-notice--error" role="alert">{questionError}</p>}
      {answer && <RecallAnswer result={answer} onFactSelect={onFactSelect} />}
    </div>
  </section>;
}
