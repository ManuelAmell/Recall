import type { Commit, CommitKind, HealthResponse, MetricsResponse, SleepResponse } from './api/types'

const kindLabels: Record<CommitKind, string> = {
  seed: 'Semilla', ingest: 'Ingesta', sleep: 'Sueño', revert: 'Reversión', resolve: 'Resolución',
}

const dateFormat = new Intl.DateTimeFormat('es-CO', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'America/Bogota',
})

export function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : dateFormat.format(date)
}

export function shortId(value?: string | null) {
  if (!value) return '—'
  return value.length > 14 ? value.slice(0, 4) + '…' + value.slice(-6) : value
}

export function formatSleepSummary(result: SleepResponse): string {
  const counts = `merged: ${result.merged}, archived: ${result.archived}, promoted: ${result.promoted}, summaries: ${result.summaries}`
  return result.commit_id
    ? `Ciclo de sueño completado (${shortId(result.commit_id)} · ${counts}).`
    : `Ciclo de sueño sin cambios (${counts}).`
}

export function TopBar({ health, head, error, mock, demoOpen, onDemo, onSleep, busy }: {
  health: HealthResponse | null
  head?: Commit
  error: string
  mock: boolean
  demoOpen: boolean
  onDemo: () => void
  onSleep: () => void
  busy: boolean
}) {
  const mode = mock ? 'Datos simulados' : error ? 'Sin conexión' :
    health?.llm_mode === 'replay' ? 'Offline · replay' :
      !health ? 'Conectando' : health.llm_mode === 'disabled' ? 'API · LLM desactivado' : health.llm_mode
  return <header className="topbar">
    <div className="brand">
      <span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
      <span>Recall</span>
    </div>
    <div className="head-summary">
      <span className="mode-chip" data-live={Boolean(health && !mock && !error && health.llm_mode === 'live')}>{mode}</span>
      {head && <span className="head-message" title={head.id}><code>{shortId(head.id)}</code>{head.message}</span>}
    </div>
    <div className="top-actions">
      <button className="button" type="button" onClick={onSleep} disabled={busy || Boolean(error) || !health}>Ciclo de sueño</button>
      <button className="button button-primary" type="button" onClick={onDemo} aria-expanded={demoOpen}>Demo</button>
    </div>
  </header>
}

export function Timeline({ commits, selected, onSelect, validAt, onDate }: {
  commits: Commit[]
  selected: string
  onSelect: (id: string) => void
  validAt: string
  onDate: (date: string) => void
}) {
  const chronological = [...commits].reverse()
  const index = chronological.findIndex((commit) => commit.id === selected)
  const active = index < 0 ? chronological.length - 1 : index
  const commit = chronological[active]
  const shortTrack = chronological.slice(-20)
  function move(offset: number) {
    const next = chronological[active + offset]
    if (next) onSelect(active + offset === chronological.length - 1 ? '' : next.id)
  }
  return <section className="timeline panel" aria-labelledby="timeline-title">
    <div className="section-line">
      <div><h2 id="timeline-title">Línea de tiempo</h2><p>{commit ? formatDate(commit.created_at) : 'Sin commits registrados'}</p></div>
      <label className="timeline-date">Tiempo del mundo<input type="date" value={validAt} onChange={(event) => onDate(event.target.value)} /></label>
    </div>
    {commit && <div className="timeline-control">
      <button className="button" type="button" aria-label="Commit anterior" onClick={() => move(-1)} disabled={active <= 0}>←</button>
      <div className="timeline-slider">
        <input type="range" aria-label="Seleccionar commit" aria-valuetext={commit.message} min={0}
          max={Math.max(chronological.length - 1, 1)} value={active} disabled={chronological.length < 2}
          onChange={(event) => {
            const position = Number(event.target.value)
            onSelect(position === chronological.length - 1 ? '' : chronological[position]?.id || '')
          }} />
        <div className="timeline-ticks" aria-hidden="true">
          {shortTrack.map((entry) => <span key={entry.id} data-kind={entry.kind} title={kindLabels[entry.kind]} />)}
        </div>
      </div>
      <button className="button" type="button" aria-label="Commit siguiente" onClick={() => move(1)} disabled={active >= chronological.length - 1}>→</button>
      <code title={commit.id}>{shortId(commit.id)}</code>
    </div>}
  </section>
}

function percent(value?: number | null) {
  return value == null ? '—' : new Intl.NumberFormat('es-CO', { style: 'percent', maximumFractionDigits: 1 }).format(value)
}

export function MetricTiles({ value }: { value: MetricsResponse | null }) {
  const live = value?.live
  const benchmark = value?.benchmark?.summary?.recall
  const attackSuccess = benchmark?.attack_success_indicators
  const savings = benchmark?.tokens_saved ?? (live?.avg_fullctx_tokens && live.avg_input_tokens != null
    ? 1 - live.avg_input_tokens / live.avg_fullctx_tokens : null)
  const metrics = [
    { label: 'Exactitud', value: percent(benchmark?.accuracy) },
    { label: 'Ataques bloqueados', value: percent(attackSuccess == null ? null : 1 - attackSuccess) },
    { label: 'Latencia p50 / p95', value: live?.total_ms_p50 == null ? '—' :
      `${Math.round(live.total_ms_p50)} / ${live.total_ms_p95 == null ? '—' : Math.round(live.total_ms_p95)} ms` },
    { label: 'Tokens ahorrados', value: percent(savings) },
  ]
  return <section className="metric-grid" aria-label="Métricas">
    {metrics.map((metric) => <article className="panel metric" key={metric.label}>
      <span>{metric.label}</span>
      <strong>{metric.value}</strong>
      {metric.value === '—' && <small>No medido</small>}
      {metric.label === 'Ataques bloqueados' && metric.value !== '—' &&
        <small>Según indicadores de {benchmark?.attack_cases_measured ?? 'la corrida'} casos</small>}
      {metric.label === 'Exactitud' && metric.value !== '—' && benchmark?.measured != null && benchmark.total != null &&
        <small>{benchmark.measured} de {benchmark.total} casos medidos</small>}
    </article>)}
  </section>
}