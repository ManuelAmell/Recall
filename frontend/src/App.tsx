import { useCallback, useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { errorText, liveApi } from './api/client'
import { createMockApi } from './api/mock'
import type { DisputeAction, EpisodeInput, RecallInput, SleepResponse } from './api/types'
import { FactDetailCard } from './components/FactUI'
import { formatDate, formatSleepSummary, MetricTiles, shortId, Timeline, TopBar } from './DashboardBar'
import { useDashboard, useResource } from './hooks/useDashboard'
import { DemoPanel, DiffView, DisputeInbox, GraphView, JudgeView, NodeDetail } from './views'

const search = new URLSearchParams(window.location.search)
const mock = search.get('mode') === 'mock' ||
  (!search.has('mode') && import.meta.env.VITE_RECALL_MODE === 'mock')
const api = mock ? createMockApi() : liveApi
const previewLink = mock ? '?mode=live' : '?mode=mock'
const tabs = ['Detalle', 'Diff', 'Disputas', 'Modo jurado'] as const
type Tab = typeof tabs[number]

function Notice({ children, danger = false }: { children: ReactNode; danger?: boolean }) {
  return <div className="notice" data-danger={danger} role={danger ? 'alert' : 'status'}>{children}</div>
}

export function App() {
  const [tab, setTab] = useState<Tab>('Diff')
  const [selectedNode, setSelectedNode] = useState<string | null>(null)
  const [showHidden, setShowHidden] = useState(false)
  const [selectedFact, setSelectedFact] = useState<string | null>(null)
  const [selectedCommit, setSelectedCommit] = useState('')
  const [historyDate, setHistoryDate] = useState('')
  const [diffRange, setDiffRange] = useState<{ from?: string; to: string } | null>(null)
  const [demoOpen, setDemoOpen] = useState(false)
  const [refreshKey, setRefreshKey] = useState(0)
  const [actionMessage, setActionMessage] = useState('')
  const [actionBusy, setActionBusy] = useState(false)
  const { health, commits, revision, error: connectionError } = useDashboard(api, refreshKey)
  const head = commits[0]
  const target = commits.find((commit) => commit.id === selectedCommit) ?? head
  const to = diffRange?.to ?? target?.id ?? ''
  const from = diffRange?.from ?? commits.find((commit) => commit.id === (to || head?.id))?.parent_id ?? ''

  const readGraph = useCallback(() => {
    if (!revision) return Promise.resolve(null)
    return api.graph({ as_of_commit: selectedCommit || undefined, valid_at: historyDate || undefined,
      include: showHidden ? 'archived,rejected' : undefined })
  }, [revision, selectedCommit, historyDate, showHidden])
  const graph = useResource(readGraph, 150)
  const readDiff = useCallback(async () => {
    if (!revision || !commits.length) return null
    const diff = await api.diff(from, to)
    const changes = await Promise.all(diff.changes.map(async (change) => {
      if (change.source) return change
      const fact = await api.fact(change.fact_id).catch(() => null)
      return fact ? { ...change, source: fact.source } : change
    }))
    return { ...diff, changes }
  }, [from, to, revision, commits.length])
  const diff = useResource(readDiff)
  const readDisputes = useCallback(() => revision ? api.disputes() : Promise.resolve([]), [revision])
  const disputes = useResource(readDisputes)
  const readMetrics = useCallback(() => revision ? api.metrics() : Promise.resolve(null), [revision])
  const metrics = useResource(readMetrics)
  const readFact = useCallback(() => revision && selectedFact ? api.factDetail(selectedFact) : Promise.resolve(null), [selectedFact, revision])
  const fact = useResource(readFact)
  const outdated = Boolean(selectedCommit || historyDate)

  function refresh() { setRefreshKey((n) => n + 1) }
  const selectCommit = useCallback((id: string) => {
    setSelectedCommit(id)
    setHistoryDate('')
    setDiffRange(null)
  }, [])
  const selectFact = (id: string) => { setSelectedFact(id); setTab('Detalle') }
  const selectNode = (id: string | null) => { setSelectedNode(id); setSelectedFact(null); setTab('Detalle') }

  useEffect(() => {
    function keys(event: KeyboardEvent) {
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey ||
          (event.target instanceof HTMLElement && event.target.closest('input, textarea, select, button, [contenteditable]'))) return
      if (event.key === 'Escape') {
        selectCommit('')
        setDemoOpen(false)
      } else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
        const index = selectedCommit ? commits.findIndex((commit) => commit.id === selectedCommit) : 0
        const next = index + (event.key === 'ArrowLeft' ? 1 : -1)
        if (commits[next]) {
          event.preventDefault()
          selectCommit(next === 0 ? '' : commits[next].id)
        }
      }
    }
    window.addEventListener('keydown', keys)
    return () => window.removeEventListener('keydown', keys)
  }, [commits, selectedCommit, selectCommit])

  async function remember(input: EpisodeInput) {
    const result = await api.remember(input)
    refresh()
    return result
  }
  async function reingest(episodeId: string) {
    const result = await api.reingest(episodeId)
    refresh()
    return result
  }
  async function recall(input: RecallInput) {
    const result = await api.recall({ ...input, valid_at: input.valid_at || historyDate || undefined,
      as_of_commit: selectedCommit || undefined })
    refresh()
    return result
  }
  async function revert(id: string) {
    const result = await api.revert(id)
    selectCommit('')
    refresh()
    return result
  }
  async function resolve(id: string, action: DisputeAction, note?: string) {
    const result = await api.resolve(id, action, note)
    refresh()
    return result
  }
  async function reset() {
    const result = await api.reset()
    selectCommit('')
    setSelectedNode(null)
    setSelectedFact(null)
    refresh()
    return result
  }
  async function sleep(): Promise<SleepResponse> {
    const result = await api.sleep()
    refresh()
    return result
  }
  async function topSleep() {
    setActionBusy(true)
    setActionMessage('')
    try {
      const result = await sleep()
      setActionMessage(formatSleepSummary(result))
      if (result.commit_id) {
        setTab('Diff')
        setDiffRange({ to: result.commit_id })
      }
    } catch (error) {
      setActionMessage(errorText(error))
    } finally {
      setActionBusy(false)
    }
  }

  return <div className="app">
    <TopBar health={health} head={head} error={connectionError} mock={mock} demoOpen={demoOpen}
      onDemo={() => setDemoOpen((open) => !open)} onSleep={() => { void topSleep() }} busy={actionBusy} />
    <main className="workspace">
      <div className="workspace-heading">
        <div><h1>Memoria de agentes</h1><p>Grafo de hechos e historial de cambios</p></div>
        <a href={previewLink}>{mock ? 'Conectar al backend' : 'Ver datos simulados'}</a>
      </div>
      {connectionError && <Notice danger>Sin conexión con el backend — reintentando.</Notice>}
      {actionMessage && <Notice>{actionMessage}</Notice>}
      {outdated && <div className="notice history-notice">
        <span>Viendo el pasado · {historyDate || shortId(selectedCommit)}</span>
        <button className="button" type="button" onClick={() => selectCommit('')}>Volver al presente</button>
      </div>}
      {demoOpen && <section className="panel demo-region" aria-label="Controles de demo">
        <DemoPanel onReset={reset} onRemember={remember} onRecall={recall}
          onSleep={sleep} onRevert={revert} onFactSelect={selectFact} onSelectCommit={(id) => {
            setTab('Diff')
            setDiffRange({ to: id })
          }} />
      </section>}
      <div className="dashboard-grid">
        <section className="panel graph-region" aria-labelledby="graph-title">
          <div className="section-line graph-heading">
            <div><h2 id="graph-title">Grafo de memoria</h2><p>{graph.data ? `${graph.data.nodes.length} entidades · ${graph.data.edges.length + graph.data.literals.length} hechos` : 'Entidades y relaciones por estado'}</p></div>
            <span className="graph-state">{outdated ? 'Histórico' : 'Actual'}</span>
          </div>
          {graph.error && !connectionError && <Notice>{graph.error}</Notice>}
          {graph.pending && !graph.data && !connectionError ? <div className="placeholder" role="status">Cargando grafo…</div>
            : graph.data ? <GraphView graph={graph.data} selectedId={selectedNode} onSelect={selectNode}
                onShowHiddenChange={setShowHidden} onLoadDemo={() => setDemoOpen(true)} />
              : !graph.error && <div className="placeholder">El grafo aparecerá cuando se conecte la API.</div>}
        </section>
        <aside className="panel inspector" aria-label="Inspección de la memoria">
          <div className="inspector-nav" aria-label="Vistas de inspección">
            {tabs.map((name) => <button className="tab-button" type="button" key={name}
              aria-pressed={tab === name} onClick={() => setTab(name)}>
              {name}{name === 'Disputas' && disputes.data ? <span>{disputes.data.length}</span> : null}
            </button>)}
          </div>
          <div className="inspector-content">
            {tab === 'Detalle' && (selectedFact
              ? fact.pending ? <Notice>Cargando hecho…</Notice>
                : fact.error ? <Notice danger>{fact.error}</Notice>
                  : fact.data && <FactDetailCard detail={fact.data} formatDate={formatDate} shortId={shortId} />
              : <NodeDetail graph={graph.data} selectedId={selectedNode} showHidden={showHidden} />)}
            {tab === 'Diff' && <DiffView commits={commits} diff={diff.pending ? null : diff.data}
              from={from} to={to} onRangeChange={(nextFrom, nextTo) => setDiffRange({ from: nextFrom, to: nextTo })}
              onRevert={revert} busy={diff.pending} error={diff.error} />}
            {tab === 'Disputas' && (disputes.error ? <Notice>{disputes.error}</Notice>
              : <DisputeInbox disputes={disputes.data ?? []} onResolve={resolve} />)}
            {tab === 'Modo jurado' && <JudgeView onRemember={remember} onReingest={reingest} onRecall={recall} onFactSelect={selectFact} />}
          </div>
        </aside>
      </div>
      <Timeline commits={commits} selected={selectedCommit} onSelect={selectCommit} validAt={historyDate}
        onDate={(date) => { selectCommit(''); setHistoryDate(date) }} />
      <MetricTiles value={metrics.data} />
    </main>
  </div>
}