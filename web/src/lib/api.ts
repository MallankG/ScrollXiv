import type {
  CandidateFile, EventKind, Page, Paper, PaperDetail, ReactionCounts, ReactionKind, ReportReason, SearchPage,
} from '../types'

/** What went wrong, in the terms the screens need. */
export type Problem = 'offline' | 'busy' | 'not_found' | 'unauthorized' | 'invalid' | 'failed'

export class ApiError extends Error {
  readonly problem: Problem
  readonly status: number
  constructor(problem: Problem, message: string, status = 0) {
    super(message)
    this.problem = problem
    this.status = status
  }
}

export const problemOf = (error: unknown): Problem => (error instanceof ApiError ? error.problem : 'failed')

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, init)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError('offline', 'Could not reach ScrollXiv')
  }
  const body = (await response.json().catch(() => null)) as { error?: { message?: string } } | null
  if (!response.ok) throw new ApiError(problemFor(response.status), body?.error?.message ?? `Error ${response.status}`, response.status)
  if (body === null) throw new ApiError('failed', 'The reply was not readable', response.status)
  return body as T
}

function problemFor(status: number): Problem {
  if (status === 429 || status === 503) return 'busy'
  if (status === 404) return 'not_found'
  if (status === 401 || status === 403) return 'unauthorized'
  if (status >= 400 && status < 500) return 'invalid'
  return 'failed'
}

export const jsonBody = (body: unknown, method = 'POST'): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

function query(params: Record<string, string | null | undefined>): string {
  const entries = Object.entries(params).filter((e): e is [string, string] => !!e[1])
  return entries.length ? `?${new URLSearchParams(entries)}` : ''
}

/** Old ids contain a slash ("hep-th/9901001"). The API route takes one path part, so it is escaped. */
const paperPath = (id: string) => `/api/papers/${encodeURIComponent(id)}`

export type NewTab = 'today' | 'week' | 'rising'
export type SearchFilters = {
  q: string
  topic?: string
  has_video?: boolean
  has_code?: boolean
  since?: string
  sort?: 'best' | 'new' | 'popular'
}

export const api = {
  candidates: () => request<CandidateFile>('/api/feed/candidates'),
  feedNew: (tab: NewTab, cursor?: string | null) => request<Page<Paper>>(`/api/feed/new${query({ tab, cursor })}`),
  feedVideos: (cursor?: string | null) => request<Page<Paper>>(`/api/feed/videos${query({ cursor })}`),
  search: (f: SearchFilters, cursor?: string | null, signal?: AbortSignal) =>
    request<SearchPage>(
      `/api/search${query({
        q: f.q, topic: f.topic, has_video: f.has_video ? '1' : null, has_code: f.has_code ? '1' : null, since: f.since, sort: f.sort, cursor,
      })}`,
      { signal },
    ),
  suggest: (q: string, signal?: AbortSignal) =>
    request<{ items: { id: string; title: string }[] }>(`/api/suggest${query({ q })}`, { signal }),
  papers: (ids: string[]) => request<{ items: Paper[] }>(`/api/papers${query({ ids: ids.join(',') })}`),
  paper: (id: string) => request<PaperDetail>(paperPath(id)),
  react: (id: string, device: string, kind: ReactionKind, on: boolean) =>
    request<ReactionCounts>(`${paperPath(id)}/react`, jsonBody({ device, kind, on })),
  report: (id: string, reason: ReportReason, details: string) =>
    request<unknown>(`${paperPath(id)}/report`, jsonBody({ reason, details })),
  events: (device: string, events: { paper_id: string; kind: EventKind; seconds?: number }[]) =>
    request<unknown>('/api/events', { ...jsonBody({ device, events }), keepalive: true }),
}
