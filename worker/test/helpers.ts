import { env, exports } from 'cloudflare:workers'
import { vi } from 'vitest'
import type { Env } from '../src/env.ts'
import { toIso } from '../src/http.ts'

export const ADMIN = { Authorization: 'Bearer test-admin-token' }
export const WORKER = { Authorization: 'Bearer test-worker-token' }
export const DEVICE = '0b9c5a51-0f5e-4c57-9d0e-3a5f0f6b1a11'

let lastIp = 0
/** Every test request comes from a new address, so the limits only matter in tests about them. */
const newIp = () => `10.${(++lastIp >> 16) & 255}.${(lastIp >> 8) & 255}.${lastIp & 255}`

export function call(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  if (!headers.has('cf-connecting-ip')) headers.set('cf-connecting-ip', newIp())
  return exports.default.fetch(new Request(`https://scrollxiv.test${path}`, { ...init, headers }))
}

// Tests read many different shapes, so this is the one place that uses `any`.
export async function json(path: string, init?: RequestInit): Promise<{ status: number; body: any; headers: Headers }> {
  const response = await call(path, init)
  return { status: response.status, body: await response.json(), headers: response.headers }
}

export const post = (path: string, body: unknown, headers: Record<string, string> = {}) =>
  json(path, { method: 'POST', body: typeof body === 'string' ? body : JSON.stringify(body), headers })

export const hoursAgo = (hours: number) => toIso(new Date(Date.now() - hours * 3600_000))
export const dayAgo = (days: number) => hoursAgo(days * 24).slice(0, 10)

export function paper(id: string, extra: Record<string, unknown> = {}) {
  return {
    id,
    title: `Paper ${id}`,
    authors: ['Ada Lovelace', 'Alan Turing'],
    abstract: `Abstract of ${id}.`,
    summary: `Summary of ${id}.`,
    topics: ['vision'],
    published_at: hoursAgo(5),
    ...extra,
  }
}

export async function addPapers(...papers: Record<string, unknown>[]) {
  const reply = await post('/api/worker/papers', { papers }, WORKER)
  if (reply.status !== 200) throw new Error(JSON.stringify(reply.body))
}

export const refreshNow = () => post('/api/worker/refresh', {}, WORKER)

export async function upload(key: string, bytes: Uint8Array | string = 'data') {
  const body = typeof bytes === 'string' ? new TextEncoder().encode(bytes) : bytes
  return json(`/api/worker/media/${key}`, { method: 'PUT', body, headers: { ...WORKER, 'Content-Length': String(body.byteLength) } })
}

const hex = (n: number) => n.toString(16).padStart(32, '0')
let lastFile = 0

export const timeline = [
  { beat: 's1.b1', scene: 's1', start: 0, end: 4, say: 'Hello.', sources: [{ id: 'abs.p1', section: 'Abstract', text: 'x'.repeat(500) }] },
]

/** Uploads three files and returns a valid body for POST /api/worker/videos. */
export async function videoBody(paperId: string, extra: Record<string, unknown> = {}, size = 10) {
  const n = ++lastFile
  const keys = { video_key: `${hex(n)}.mp4`, thumbnail_key: `${hex(n)}.jpg`, captions_key: `${hex(n)}.vtt` }
  await upload(keys.video_key, new Uint8Array(size))
  await upload(keys.thumbnail_key)
  await upload(keys.captions_key)
  return {
    paper_id: paperId,
    title: `Video about ${paperId}`,
    takeaway: 'One idea.',
    ...keys,
    duration: 90.5,
    width: 1080,
    height: 1920,
    storyboard: { paper_id: paperId, scenes: [{ id: 's1' }, { id: 's2' }] },
    timeline,
    scenes: [{ id: 's1', template: 'TokenRow', attempts: 1, used_fallback: false }],
    model: 'test-model',
    prompt_version: 'v1',
    ...extra,
  }
}

export async function addVideo(paperId: string, extra: Record<string, unknown> = {}, size?: number) {
  const body = await videoBody(paperId, extra, size)
  const reply = await post('/api/worker/videos', body, WORKER)
  if (reply.status !== 201) throw new Error(JSON.stringify(reply.body))
  return { id: reply.body.id as string, ...body }
}

export async function publishVideo(paperId: string, extra: Record<string, unknown> = {}, size?: number) {
  const video = await addVideo(paperId, extra, size)
  const reply = await post(`/api/admin/videos/${video.id}/approve`, {}, ADMIN)
  if (reply.status !== 200) throw new Error(JSON.stringify(reply.body))
  return video
}

export const hfPaper = (id: string, extra: Record<string, unknown> = {}) => ({
  id,
  title: `Hugging Face ${id}`,
  summary: 'A robot learns to walk. It uses reinforcement learning. It works.',
  authors: [{ name: 'Grace Hopper' }, { name: 'Hidden', hidden: true }],
  publishedAt: '2026-01-02T00:00:00.000Z',
  upvotes: 7,
  githubRepo: 'https://github.com/example/robot',
  githubStars: 42,
  ...extra,
})

/** Answers outbound requests. `reply` gets the address and returns a body, a Response, or throws. */
export function mockHuggingFace(reply: (url: URL) => unknown) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const answer = await reply(new URL(input instanceof Request ? input.url : String(input)))
    return answer instanceof Response ? answer : Response.json(answer)
  })
}

/** Counts database statements, because the free plan allows 50 per request. */
export function countingEnv(): { env: Env; count: () => number } {
  let count = 0
  const DB = new Proxy(env.DB, {
    get(target, name) {
      if (name === 'prepare') {
        return (sql: string) => {
          count++
          return target.prepare(sql)
        }
      }
      const value = Reflect.get(target, name)
      return typeof value === 'function' ? value.bind(target) : value
    },
  })
  return { env: { ...env, DB }, count: () => count }
}

/** Limits are counted per clock minute. A test that must hit one waits when a new minute is about to begin. */
export async function sameMinute() {
  const left = 60_000 - (Date.now() % 60_000)
  if (left < 15_000) await new Promise((done) => setTimeout(done, left + 50))
}
