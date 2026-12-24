import { jsonBody, request } from '../lib/api'
import type { TimelineEntry, Video } from '../types'

export type ReviewVideo = Omit<Video, 'published_at'> & {
  paper_id: string
  paper_title: string
  timeline: TimelineEntry[]
  scenes: { id?: string; template?: string; attempts?: number; used_fallback?: boolean }[]
  storyboard: { one_idea?: string }
  model: string
  prompt_version: string
  created_at: string
}
export type Job = {
  id: string
  kind: 'make_video' | 'redo_scene'
  paper_id: string
  paper_title: string | null
  priority: number
  status: 'queued' | 'running' | 'done' | 'failed'
  attempts: number
  run_after: string | null
  locked_by: string | null
  error: string | null
  updated_at: string
}
export type Report = {
  id: number
  paper_id: string
  paper_title: string | null
  reason: string
  details: string
  created_at: string
  resolved_at: string | null
}

const KEY = 'scrollxiv.admin'
/** Kept only until the tab closes. */
export const token = {
  get: () => sessionStorage.getItem(KEY),
  set: (value: string) => sessionStorage.setItem(KEY, value),
  clear: () => sessionStorage.removeItem(KEY),
}

function call<T>(path: string, body?: unknown): Promise<T> {
  const init: RequestInit = body === undefined ? {} : jsonBody(body)
  return request<T>(`/api/admin${path}`, {
    ...init,
    cache: 'no-store',
    headers: { ...(init.headers as Record<string, string>), Authorization: `Bearer ${token.get()}` },
  })
}

export const admin = {
  review: () => call<{ items: ReviewVideo[] }>('/review'),
  approve: (id: string) => call<unknown>(`/videos/${id}/approve`, {}),
  reject: (id: string, note: string) => call<unknown>(`/videos/${id}/reject`, { note }),
  redo: (id: string, scene: string, note: string) => call<unknown>(`/videos/${id}/scenes/${scene}/redo`, { note }),
  queue: () => call<{ items: Job[] }>('/queue'),
  add: (paper_id: string) => call<unknown>('/queue', { paper_id }),
  reports: () => call<{ items: Report[] }>('/reports'),
  resolve: (id: number) => call<unknown>(`/reports/${id}/resolve`, {}),
}
