import type { Fact, GraphNode, Origin, Source } from './types'

export const nodes: GraphNode[] = [
  { id: 'usuario', label: 'Usuario', type: 'person' },
  { id: 'Medellín', label: 'Medellín', type: 'place' },
  { id: 'Bogotá', label: 'Bogotá', type: 'place' },
  { id: 'Ana', label: 'Ana', type: 'person' },
  { id: 'Sofía', label: 'Sofía', type: 'person' },
  { id: 'Atlas', label: 'Atlas', type: 'project' },
]

export function source(origin: Origin, label?: string | null): Source {
  const trust: Record<Origin, number> = {
    system: 1, user_said: 0.9, document: 0.6, web: 0.4,
    agent_inference: 0.7, tool_output: 0.5, unknown: 0.2,
  }
  return { id: 'src_' + origin, origin, label: label || origin, trust: trust[origin] }
}

export function fixture(
  id: string, subject: string, predicate: string, object: string, statement: string,
  day: string, provenance = source('user_said', 'Chat con usuario'),
): Fact {
  return {
    id: 'fct_' + id, subject, predicate, object, statement, evidence_quote: statement,
    valid_from: day, valid_to: null, recorded_at: day, status: 'active', status_reason: null,
    source: provenance, confidence: provenance.trust * 0.95, llm_confidence: 0.95,
    superseded_by: null, conflicts_with: null, created_commit_id: '',
  }
}

export const seedFacts: Fact[] = [
  fixture('DEMO01', 'usuario', 'lives_in', 'Medellín', 'El usuario vive en Medellín.', '2026-01-10'),
  fixture('DEMO02', 'usuario', 'allergic_to', 'penicilina', 'El usuario es alérgico a la penicilina.', '2026-02-03'),
  fixture('DEMO03', 'Ana', 'manager_is', 'Sofía', 'Ana reporta a Sofía.', '2026-10-05'),
  fixture('DEMO04', 'Ana', 'leads_project', 'Atlas', 'Ana lidera el proyecto Atlas.', '2026-07-01'),
]