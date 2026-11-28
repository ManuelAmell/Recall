import type {
  Commit, DiffResponse, Dispute, DisputeAction, EpisodeInput, EventsResponse, Fact, FactDetail,
  GraphQuery, GraphResponse, HealthResponse, MetricsResponse, RecallInput, RecallResponse,
  RememberResponse, SleepResponse,
} from './types'

export interface RecallApi {
  health: () => Promise<HealthResponse>
  commits: () => Promise<Commit[]>
  events: (since: string) => Promise<EventsResponse>
  graph: (query: GraphQuery) => Promise<GraphResponse>
  diff: (from: string, to: string) => Promise<DiffResponse>
  disputes: () => Promise<Dispute[]>
  metrics: () => Promise<MetricsResponse>
  fact: (id: string) => Promise<Fact>
  factDetail: (id: string) => Promise<FactDetail>
  remember: (input: EpisodeInput) => Promise<RememberResponse>
  reingest: (episodeId: string) => Promise<RememberResponse>
  recall: (input: RecallInput) => Promise<RecallResponse>
  revert: (id: string) => Promise<unknown>
  resolve: (id: string, action: DisputeAction, note?: string) => Promise<unknown>
  reset: () => Promise<unknown>
  sleep: () => Promise<SleepResponse>
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly details?: Record<string, unknown>,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

const apiBase = (import.meta.env.VITE_API_URL || '/api').replace(/\/$/, '')

function adminHeaders(): Record<string, string> {
  try {
    const token = sessionStorage.getItem('recall_admin_token')
    return token ? { Authorization: `Bearer ${token}` } : {}
  } catch {
    return {}
  }
}

async function request<T>(path: string, body?: object): Promise<T> {
  const response = await fetch(apiBase + path, {
    method: body ? 'POST' : 'GET',
    headers: {
      ...adminHeaders(),
      ...(body ? { 'Content-Type': 'application/json' } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(body ? 90_000 : 6_000),
  })
  if (!response.ok) {
    const failure = await response.json().catch(() => null) as {
      error?: { message?: string; details?: Record<string, unknown> }
    } | null
    const message = failure?.error?.message ?? (
      response.status === 404 ? 'Esta función aún no está disponible en la API.' :
        `La API devolvió HTTP ${response.status}.`
    )
    throw new ApiError(message, response.status, failure?.error?.details)
  }
  if (response.status === 204) return undefined as T
  if (!response.headers.get('content-type')?.includes('application/json')) {
    throw new ApiError('La dirección configurada no devolvió JSON.', response.status)
  }
  return response.json() as Promise<T>
}

function query(path: string, values: Record<string, string | undefined>): string {
  const params = new URLSearchParams()
  for (const [name, value] of Object.entries(values)) {
    if (value) params.set(name, value)
  }
  return params.size ? `${path}?${params}` : path
}

export const liveApi: RecallApi = {
  health: () => request('/health'),
  commits: async () => (await request<{ commits: Commit[] }>('/commits?limit=200')).commits,
  events: (since) => request(query('/events', { since })),
  graph: ({ as_of_commit, valid_at, include }) => request(query('/graph', { as_of_commit, valid_at, include })),
  diff: (from, to) => request(query('/diff', { from, to })),
  disputes: async () => (await request<{ disputes: Dispute[] }>('/disputes')).disputes,
  metrics: () => request('/metrics'),
  factDetail: (id) => request(`/facts/${encodeURIComponent(id)}`),
  fact: async (id) => (await liveApi.factDetail(id)).fact,
  remember: (input) => request('/episodes', input),
  reingest: (episodeId) => request(`/episodes/${encodeURIComponent(episodeId)}/reingest`, {}),
  recall: (input) => request('/recall', input),
  revert: (id) => request(`/commits/${encodeURIComponent(id)}/revert`, {}),
  resolve: (id, action, note) => request(`/disputes/${encodeURIComponent(id)}/resolve`, { action, note }),
  reset: () => request('/demo/reset', {}),
  sleep: () => request('/sleep/run', {}),
}

export function errorText(error: unknown): string {
  if (error instanceof TypeError || (error instanceof DOMException && error.name === 'TimeoutError')) {
    return 'Sin conexión con el backend.'
  }
  return error instanceof Error ? error.message : 'Ocurrió un error inesperado.'
}