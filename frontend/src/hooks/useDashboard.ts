import { useEffect, useRef, useState } from 'react'
import { ApiError, errorText } from '../api/client'
import type { RecallApi } from '../api/client'
import type { Commit, HealthResponse } from '../api/types'

export interface Resource<T> {
  data: T | null
  error: string
  pending: boolean
}

export function useResource<T>(read: () => Promise<T>, debounce = 0): Resource<T> {
  const [result, setResult] = useState<{
    read: () => Promise<T>
    data: T | null
    error: string
  } | null>(null)

  useEffect(() => {
    let stale = false
    const timer = window.setTimeout(async () => {
      try {
        const data = await read()
        if (!stale) setResult({ read, data, error: '' })
      } catch (error) {
        if (!stale) setResult((last) => ({ read, data: last?.data ?? null, error: errorText(error) }))
      }
    }, debounce)
    return () => {
      stale = true
      window.clearTimeout(timer)
    }
  }, [read, debounce])

  return { data: result?.data ?? null, error: result?.read === read ? result.error : '', pending: result?.read !== read }
}

interface DashboardState {
  health: HealthResponse | null
  commits: Commit[]
  revision: number
  error: string
}

export function useDashboard(api: RecallApi, refreshKey: number): DashboardState {
  const [state, setState] = useState<DashboardState>({ health: null, commits: [], revision: 0, error: '' })
  const last = useRef<DashboardState | null>(null)

  useEffect(() => {
    let stale = false
    let timer: number
    let eventsSupported = true

    function publish(next: DashboardState) {
      if (stale) return
      last.current = next
      setState(next)
    }

    async function poll(force = false) {
      try {
        const previous = last.current
        if (!force && previous?.health && !previous.error && eventsSupported) {
          try {
            const since = previous.health.head_commit_id
            const events = await api.events(since ?? '')
            if (events.head === since) return
            const commits = [...events.commits].reverse().concat(previous.commits).slice(0, 200)
            if (commits[0]?.id === events.head) {
              publish({
                health: { ...previous.health, head_commit_id: events.head },
                commits, revision: previous.revision + 1, error: '',
              })
              return
            }
          } catch (error) {
            if (error instanceof ApiError && error.status === 404 && !error.details?.commit_id) {
              eventsSupported = false
            }
            // Tras un reset, el commit usado como cursor puede dejar de existir.
          }
        }
        const health = await api.health()
        const changed = force || !previous || Boolean(previous.error) ||
          previous.health?.head_commit_id !== health.head_commit_id
        const commits = changed ? await api.commits() : previous.commits
        publish({ health, commits, revision: (previous?.revision ?? 0) + Number(changed), error: '' })
      } catch (error) {
        if (stale) return
        const previous = last.current ?? { health: null, commits: [], revision: 0, error: '' }
        publish({ ...previous, error: errorText(error) })
      } finally {
        if (!stale) timer = window.setTimeout(() => void poll(), 2000)
      }
    }
    void poll(true)
    return () => {
      stale = true
      window.clearTimeout(timer)
    }
  }, [api, refreshKey])

  return state
}