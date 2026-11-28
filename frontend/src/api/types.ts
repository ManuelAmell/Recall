// Contrato REST de docs/03-api-mcp.md y backend/src/recall/api/schemas.py.

export type Origin = 'system' | 'user_said' | 'agent_inference' | 'document' |
  'tool_output' | 'web' | 'unknown'
export type FactStatus = 'active' | 'superseded' | 'disputed' | 'rejected' | 'archived'
export type EntityType = 'person' | 'org' | 'place' | 'project' | 'thing' | 'concept'
export type CommitKind = 'seed' | 'ingest' | 'sleep' | 'revert' | 'resolve'
export type OpKind = 'create' | 'supersede' | 'dispute' | 'reject' | 'promote' |
  'merge' | 'archive' | 'restore' | 'resolve'
export type DisputeAction = 'keep_current' | 'accept_new' | 'reject_both'

export interface Source {
  id: string
  origin: Origin
  label: string
  trust: number
  uri?: string | null
}

export interface Fact {
  id: string
  subject: string
  predicate: string
  object: string
  statement: string
  evidence_quote: string
  valid_from: string | null
  valid_to: string | null
  recorded_at: string
  status: FactStatus
  status_reason: string | null
  confidence: number
  llm_confidence: number
  source: Source
  superseded_by: string | null
  conflicts_with: string | null
  created_commit_id: string
}

export interface Dispute {
  disputed: Fact
  current: Fact | null
  reason: 'conflicts_with_trusted' | 'low_confidence'
  corroborations: number
}

export interface Commit {
  id: string
  parent_id: string | null
  branch: string
  kind: CommitKind
  message: string
  author: string
  created_at: string
  ops_count: number
  episode_id?: string | null
  reverts_commit_id?: string | null
}

export interface GraphNode {
  id: string
  label: string
  type: EntityType
}
export interface GraphEdge {
  id: string
  source: string
  target: string
  predicate: string
  status: FactStatus
  confidence: number
}
export interface GraphLiteral {
  fact_id: string
  entity_id: string
  predicate: string
  value: string
  status: FactStatus
}
export interface GraphResponse {
  as_of_commit: string | null
  nodes: GraphNode[]
  edges: GraphEdge[]
  literals: GraphLiteral[]
}

export interface DiffChange {
  fact_id: string
  op: OpKind
  statement: string | null
  before: Record<string, unknown> | null
  after: Record<string, unknown> | null
  source?: Source
}
export interface DiffResponse {
  from: string | null
  to: string | null
  changes: DiffChange[]
}

export interface EpisodeInput {
  content: string
  origin: Origin
  source_label?: string | null
  source_uri?: string | null
  occurred_at?: string | null
}
export interface RememberResponse {
  commit_id: string
  episode_id: string
  injection_suspected: boolean
  duplicate?: boolean
  failure_reason?: string | null
  facts: Array<Pick<Fact, 'id' | 'statement' | 'status' | 'confidence'> &
    Partial<Pick<Fact, 'valid_to' | 'superseded_by'>>>
}

export interface RecallInput {
  question: string
  valid_at?: string | null
  as_of_commit?: string | null
  max_facts?: number
}
export interface RecallResponse {
  answer: string
  citations: { fact_id: string; supports: string }[]
  disputed_mentioned: string[]
  insufficient_evidence: boolean
  metrics?: {
    retrieval_ms?: number | null
    total_ms?: number | null
    input_tokens?: number | null
    output_tokens?: number | null
  }
}

export interface FactOp {
  commit_id: string
  seq: number
  op: OpKind
  before: Record<string, unknown> | null
  after: Record<string, unknown> | null
}

export interface FactDetail {
  fact: Fact
  sources: Source[]
  ops: FactOp[]
}

export interface SleepResponse {
  commit_id: string | null
  merged: number
  archived: number
  promoted: number
  summaries: number
  duration_ms: number
}

export interface HealthResponse {
  status: string
  head_commit_id: string | null
  llm_mode: string
}
export interface EventsResponse {
  commits: Commit[]
  head: string | null
}
export interface MetricsResponse {
  live?: {
    queries?: number
    retrieval_ms_p50?: number | null
    total_ms_p50?: number | null
    total_ms_p95?: number | null
    avg_input_tokens?: number | null
    avg_fullctx_tokens?: number | null
  }
  benchmark?: {
    run_id?: string | null
    status?: string
    file?: string
    error?: string
    summary?: {
      recall?: {
        accuracy?: number | null
        attack_success_indicators?: number | null
        attack_cases_measured?: number
        tokens_saved?: number | null
        measured?: number
        total?: number
      }
    }
  }
}

export interface GraphQuery {
  as_of_commit?: string
  valid_at?: string
  include?: string
}