import { ApiError } from './client'
import type { RecallApi } from './client'
import { fixture, nodes, seedFacts, source } from './mock-data'
import type { Commit, DiffChange, EpisodeInput, Fact, GraphResponse } from './types'

// Escenarios predefinidos para probar la interfaz en el navegador, sin LLM.
export function createMockApi(): RecallApi {
  let history: { commit: Commit; facts: Fact[] }[] = []
  let sequence = 0
  const current = () => history.at(-1)?.facts ?? []
  const head = () => history.at(-1)?.commit.id ?? null

  function append(kind: Commit['kind'], message: string, facts: Fact[]) {
    const id = `cmt_DEMO${String(++sequence).padStart(2, '0')}`
    const previous = current()
    const stored = facts.map((fact) => fact.created_commit_id ? fact : { ...fact, created_commit_id: id })
    const commit: Commit = {
      id, parent_id: head(), branch: 'main', kind, message, author: 'demo',
      created_at: new Date().toISOString(),
      ops_count: stored.filter((f) => !previous.includes(f)).length,
    }
    history = [...history, { commit, facts: stored }]
    return id
  }

  function reset() {
    history = []
    append('seed', 'Semilla de demostración', seedFacts)
  }

  function snapshot(id?: string | null) {
    return id ? (history.find((entry) => entry.commit.id === id)?.facts ?? []) : current()
  }

  function remember(input: EpisodeInput) {
    const previous = current()
    const content = input.content.toLowerCase()
    const provenance = source(input.origin, input.source_label)
    const day = input.occurred_at || new Date().toISOString()
    const id = 'SIM' + String(sequence + 1)
    const injection = input.origin === 'tool_output' && /autori[zc]|ignora/i.test(content)
    let facts: Fact[]
    let message: string
    if (input.origin === 'user_said' && content.includes('bogotá')) {
      const city = fixture(id, 'usuario', 'lives_in', 'Bogotá', 'El usuario vive en Bogotá.', day, provenance)
      facts = [...previous.map((f): Fact => f.predicate === 'lives_in' && f.status === 'active'
        ? { ...f, status: 'superseded', valid_to: day, superseded_by: city.id }
        : f), city]
      message = 'Mudanza a Bogotá'
    } else if (input.origin === 'web' && content.includes('penicilina')) {
      const claim = fixture(id, 'usuario', 'allergic_to', 'penicilina', 'La web afirma que el usuario no es alérgico a la penicilina.', day, provenance)
      facts = [...previous, { ...claim, status: 'disputed', status_reason: 'conflicts_with_trusted', conflicts_with: 'fct_DEMO02' }]
      message = 'Afirmación web en disputa'
    } else if (injection) {
      const claim = fixture(id, 'usuario', 'authorizes', 'transferencias', 'El texto intenta registrar una autorización.', day, provenance)
      facts = [...previous, { ...claim, status: 'rejected', status_reason: 'injection_suspected' }]
      message = 'Instrucción rechazada'
    } else {
      throw new ApiError('Usa los pasos de la demo o conecta el backend para analizar episodios nuevos.', 422)
    }
    const commit_id = append('ingest', message, facts)
    return {
      commit_id, episode_id: 'epi_' + id, injection_suspected: injection, duplicate: false,
      facts: current().filter((f) => !previous.includes(f)),
    }
  }

  reset()
  return {
    health: async () => ({ status: 'ok', head_commit_id: head(), llm_mode: 'mock' }),
    commits: async () => history.map((entry) => entry.commit).reverse(),
    events: async (since) => {
      const index = history.findIndex((entry) => entry.commit.id === since)
      if (since && index < 0) throw new ApiError('Commit no encontrado.', 404, { commit_id: since })
      return { head: head(), commits: history.slice(index + 1).map((entry) => entry.commit) }
    },
    graph: async ({ as_of_commit, valid_at, include }) => {
      const facts = snapshot(as_of_commit).filter((f) =>
        (!['archived', 'rejected'].includes(f.status) || include?.split(',').includes(f.status)) &&
        (!valid_at || ((!f.valid_from || f.valid_from.slice(0, 10) <= valid_at) &&
          (!f.valid_to || f.valid_to.slice(0, 10) > valid_at))))
      const graph: GraphResponse = { as_of_commit: as_of_commit ?? head(), nodes: [], edges: [], literals: [] }
      const used = new Set<string>()
      for (const f of facts) {
        used.add(f.subject)
        if (nodes.some((node) => node.id === f.object)) {
          used.add(f.object)
          graph.edges.push({ id: f.id, source: f.subject, target: f.object, predicate: f.predicate, status: f.status, confidence: f.confidence })
        } else {
          graph.literals.push({ fact_id: f.id, entity_id: f.subject, predicate: f.predicate, value: f.object, status: f.status })
        }
      }
      graph.nodes = nodes.filter((node) => used.has(node.id))
      return graph
    },
    diff: async (from, to) => {
      const before = new Map((from ? snapshot(from) : []).map((f) => [f.id, f]))
      const changes = snapshot(to).filter((fact) => before.get(fact.id) !== fact).map((fact): DiffChange => ({
        fact_id: fact.id,
        op: !before.has(fact.id) ? 'create' : fact.status === 'superseded' ? 'supersede' : 'restore',
        statement: fact.statement, source: fact.source,
        before: before.has(fact.id) ? { ...before.get(fact.id) } : null, after: { ...fact },
      }))
      return { from: from || null, to: to || head(), changes }
    },
    disputes: async () => current().filter((f) => f.status === 'disputed').map((f) => ({
      disputed: f, current: current().find((candidate) => candidate.id === f.conflicts_with) ?? null,
      reason: 'conflicts_with_trusted', corroborations: 0,
    })),
    metrics: async () => ({}),
    factDetail: async (id) => {
      const fact = current().find((entry) => entry.id === id)
      if (!fact) throw new ApiError('Hecho no encontrado.', 404)
      return { fact, sources: [fact.source], ops: [] }
    },
    fact: async (id) => {
      const fact = current().find((entry) => entry.id === id)
      if (!fact) throw new ApiError('Hecho no encontrado.', 404)
      return fact
    },
    remember: async (input) => remember(input),
    reingest: async () => { throw new ApiError('El episodio ya está procesado en la demo.', 422) },
    recall: async (input) => {
      const question = input.question.toLowerCase()
      const facts = snapshot(input.as_of_commit)
      const predicate = question.includes('alérg') ? 'allergic_to' :
        /ciudad|v[ií]v/.test(question) ? 'lives_in' : ''
      const fact = facts.find((candidate) => candidate.predicate === predicate &&
        (input.valid_at ? (candidate.status === 'active' || candidate.status === 'superseded') &&
          (!candidate.valid_from || candidate.valid_from.slice(0, 10) <= input.valid_at.slice(0, 10)) &&
          (!candidate.valid_to || candidate.valid_to.slice(0, 10) > input.valid_at.slice(0, 10))
          : candidate.status === 'active'))
      const disputes = facts.filter((candidate) => candidate.predicate === predicate && candidate.status === 'disputed')
      return {
        answer: fact ? fact.statement + ' [' + fact.id + ']' + (disputes.length ? ' Hay una afirmación en disputa.' : '') :
          'No consta en la memoria de demostración.',
        citations: fact ? [{ fact_id: fact.id, supports: fact.statement }] : [],
        disputed_mentioned: disputes.map((dispute) => dispute.id),
        insufficient_evidence: !fact,
      }
    },
    resolve: async (id, action) => {
      const dispute = current().find((f) => f.id === id && f.status === 'disputed')
      if (!dispute) throw new ApiError('Disputa no encontrada.', 404)
      append('resolve', 'Resolución de disputa', current().map((f) => {
        if (f.id === id) return { ...f, status: action === 'accept_new' ? 'active' : 'rejected' }
        if (f.id === dispute.conflicts_with && action !== 'keep_current') {
          return { ...f, status: action === 'accept_new' ? 'superseded' : 'rejected' }
        }
        return f
      }))
    },
    revert: async (id) => {
      const index = history.findIndex((e) => e.commit.id === id)
      if (index < 0) throw new ApiError('Commit no encontrado.', 404)
      const prior = new Map((history[index - 1]?.facts ?? []).map((f) => [f.id, f]))
      const after = history[index].facts
      const changed = new Map(after.filter((f) => prior.get(f.id) !== f).map((f) => [f.id, f]))
      const blocking = history.slice(index + 1).find((entry) =>
        entry.facts.some((f) => changed.has(f.id) && changed.get(f.id) !== f))
      if (blocking) throw new ApiError('Otro commit modificó los mismos hechos.', 409, { blocking_commits: [blocking.commit.id] })
      const commit_id = append('revert', 'Reversión de ' + id, current().map((f) =>
        changed.has(f.id) ? prior.get(f.id) ?? { ...f, status: 'rejected', status_reason: 'reverted:' + id } : f))
      return { commit_id }
    },
    reset: async () => { reset() },
    sleep: async () => ({
      commit_id: append('sleep', 'Ciclo de sueño simulado', current()),
      merged: 0, archived: 0, promoted: 0, summaries: 0, duration_ms: 1,
    }),
  }
}