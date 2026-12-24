import { useEffect, useState } from 'react'
import type { PaperDetail } from '../types'
import { api, problemOf, type Problem } from '../lib/api'

const loaded = new Map<string, PaperDetail>()
const loading = new Map<string, Promise<PaperDetail>>()

export function fetchDetail(id: string): Promise<PaperDetail> {
  const known = loaded.get(id)
  if (known) return Promise.resolve(known)
  let promise = loading.get(id)
  if (!promise) {
    promise = api
      .paper(id)
      .then((detail) => {
        loaded.set(id, detail)
        return detail
      })
      .finally(() => loading.delete(id))
    loading.set(id, promise)
  }
  return promise
}

export const clearDetails = () => loaded.clear()

type State = { detail: PaperDetail | null; problem: Problem | null; retry: () => void }

/** Loads the full paper. `delay` avoids a request for every paper someone swipes past. */
export function useDetail(id: string, delay = 0): State {
  const [result, setResult] = useState<{ id: string; detail: PaperDetail | null; problem: Problem | null } | null>(null)
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let current = true
    const load = () =>
      fetchDetail(id).then(
        (detail) => current && setResult({ id, detail, problem: null }),
        (error: unknown) => current && setResult({ id, detail: null, problem: problemOf(error) }),
      )
    const timer = setTimeout(load, loaded.has(id) ? 0 : delay)
    return () => {
      current = false
      clearTimeout(timer)
    }
  }, [id, delay, attempt])
  const own = result?.id === id ? result : null
  return {
    detail: own?.detail ?? loaded.get(id) ?? null,
    problem: own?.problem ?? null,
    retry: () => {
      setResult(null)
      setAttempt((n) => n + 1)
    },
  }
}
