import type { Env } from './env.ts'
import { ApiError, isoTime } from './http.ts'
import { paperIn, savePapers, type PaperIn } from './papers.ts'

const TIMEOUT_MS = 3000
const CACHE_SECONDS = 24 * 3600
const KEEP = 20

type HfPaper = {
  id?: string
  title?: string
  summary?: string
  ai_summary?: string
  authors?: { name?: string; hidden?: boolean }[]
  publishedAt?: string
  submittedOnDailyAt?: string
  upvotes?: number
  githubRepo?: string
  githubStars?: number
}

/** Null when Hugging Face is slow, down or refuses us. */
async function getJson(url: string): Promise<{ status: number; body: unknown } | null> {
  try {
    const response = await fetch(url, { headers: { Accept: 'application/json' }, signal: AbortSignal.timeout(TIMEOUT_MS) })
    if (response.status === 404) return { status: 404, body: null }
    if (!response.ok) throw new Error(`status ${response.status}`)
    return { status: 200, body: await response.json() }
  } catch (error) {
    console.warn(`Hugging Face failed: ${error}`)
    return null
  }
}

const oneLine = (text: string) => text.replace(/\s+/g, ' ').trim()

export function toPaperIn(hf: HfPaper, comments?: number): PaperIn | null {
  const abstract = oneLine(hf.summary ?? '')
  const parsed = paperIn.safeParse({
    id: hf.id,
    title: oneLine(hf.title ?? ''),
    authors: (hf.authors ?? []).flatMap((a) => (a.name && !a.hidden ? [a.name] : [])),
    abstract,
    summary: oneLine(hf.ai_summary ?? '') || abstract.split(/(?<=[.!?]) (?=[A-Z])/).slice(0, 2).join(' '),
    code_url: hf.githubRepo && /^https?:\/\//.test(hf.githubRepo) ? hf.githubRepo : null,
    published_at: hf.publishedAt,
    featured_at: hf.submittedOnDailyAt,
    votes: hf.upvotes,
    comments,
    stars: hf.githubStars,
  })
  return parsed.success ? parsed.data : null
}

async function cached(env: Env, key: string): Promise<string[] | null> {
  const row = await env.DB.prepare('SELECT results FROM search_cache WHERE query = ? AND expires_at > ?')
    .bind(key, isoTime())
    .first<{ results: string }>()
  return row && JSON.parse(row.results)
}

async function remember(env: Env, key: string, ids: string[]): Promise<void> {
  await env.DB.prepare('INSERT OR REPLACE INTO search_cache (query, results, expires_at) VALUES (?, ?, ?)')
    .bind(key, JSON.stringify(ids), isoTime(CACHE_SECONDS))
    .run()
}

/** Ids of matching papers, which are added to our index. `mayFetch` is asked only when the cache has no answer. */
export async function searchHuggingFace(env: Env, query: string, mayFetch: () => Promise<boolean>): Promise<string[]> {
  const key = `search:${query.toLowerCase().replace(/\s+/g, ' ').trim()}`
  const known = await cached(env, key)
  if (known) return known
  if (!(await mayFetch())) return []
  const reply = await getJson(`${env.HF_BASE}/api/papers/search?${new URLSearchParams({ q: query, limit: String(KEEP) })}`)
  if (!reply || (reply.status === 200 && !Array.isArray(reply.body))) return []
  const items = (reply.body ?? []) as { paper?: HfPaper; numComments?: number }[]
  const papers = items.slice(0, KEEP).flatMap((item) => toPaperIn(item.paper ?? {}, item.numComments) ?? [])
  await savePapers(env.DB, papers, { onlyNew: true })
  const ids = papers.map((p) => p.id)
  await remember(env, key, ids)
  return ids
}

export const lookupFailed = () => new ApiError(503, 'lookup_failed', 'We could not look up this paper right now, try again soon')

export type Lookup = 'found' | 'missing' | 'failed'

/** Makes sure a paper is in our database, asking Hugging Face when it is not. */
export async function findPaper(env: Env, id: string, beforeFetch?: () => Promise<void>): Promise<Lookup> {
  const have = await env.DB.prepare('SELECT 1 FROM papers WHERE id = ?').bind(id).first()
  if (have) return 'found'
  const key = `missing:${id}`
  if (await cached(env, key)) return 'missing'
  await beforeFetch?.()
  const reply = await getJson(`${env.HF_BASE}/api/papers/${id}`)
  if (!reply) return 'failed'
  const paper = reply.status === 200 ? toPaperIn((reply.body ?? {}) as HfPaper) : null
  if (paper?.id !== id) {
    await remember(env, key, [])
    return 'missing'
  }
  await savePapers(env.DB, [paper], { onlyNew: true })
  return 'found'
}
