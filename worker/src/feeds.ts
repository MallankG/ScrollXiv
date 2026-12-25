import type { Context } from 'hono'
import { z } from 'zod'
import { cachedValue, CANDIDATES_KEY, isFresh } from './cache.ts'
import type { App, Env } from './env.ts'
import { check, decodeCursor, encodeCursor, isoTime } from './http.ts'
import { loadPapers, PAPER_COLUMNS, plural, toPaper, type PaperRow } from './papers.ts'
import { VOTES_GAINED } from './score.ts'
import { TOPIC_IDS, topicLabel } from './topics.ts'

const PAGE = 20
const TOP = 10
const MAX_PER_TOPIC = 3
const EARLY_PLACES = [3, 7] // fourth and eighth, so the hottest papers still come first
const LIST_LIMIT = 500
const CANDIDATES = 300
const CANDIDATE_VIDEOS = 200 // leaves room for paper cards

/** `votes` counts all votes, or for Rising only those gained this week. */
export type Entry = { id: string; topics: string[]; votes: number }

const topicFilter = z.enum(['', ...TOPIC_IDS]).default('')
const cursorField = z.string().max(300).optional()

/**
 * The first ten places get at most three papers of one main topic, and two places go to papers
 * without votes that share a topic with the hottest papers.
 */
export function mixTop(ranked: Entry[]): { order: Entry[]; early: Set<string> } {
  const hotTopics = new Set(ranked.slice(0, 5).filter((e) => e.votes > 0).flatMap((e) => e.topics))
  const picks = ranked.filter((e) => e.votes === 0 && e.topics.some((t) => hotTopics.has(t)))
  const early = new Set<string>()
  const top: Entry[] = []
  const used = new Set<string>()
  const perTopic = new Map<string, number>()

  const fits = (e: Entry) => !used.has(e.id) && (perTopic.get(e.topics[0] ?? e.id) ?? 0) < MAX_PER_TOPIC
  const take = (e: Entry) => {
    const main = e.topics[0] ?? e.id
    perTopic.set(main, (perTopic.get(main) ?? 0) + 1)
    used.add(e.id)
    top.push(e)
  }
  while (top.length < TOP) {
    const pick = EARLY_PLACES.includes(top.length) ? picks.find(fits) : undefined
    const next = pick ?? ranked.find(fits)
    if (!next) break
    if (pick) early.add(pick.id)
    take(next)
  }
  return { order: [...top, ...ranked.filter((e) => !used.has(e.id))], early }
}

async function rankedList(env: Env, tab: 'today' | 'week' | 'rising'): Promise<Entry[]> {
  return cachedValue(env, `new:${tab}`, async () => {
    const statement =
      tab === 'rising'
        ? env.DB.prepare(
            `SELECT id, topics, gained AS votes FROM (
               SELECT id, topics, stars_gained, ${VOTES_GAINED} AS gained
               FROM (SELECT * FROM papers WHERE hot > 0 ORDER BY hot DESC LIMIT 2000) papers)
             WHERE gained > 0 OR stars_gained > 0
             ORDER BY ln(1 + gained) + 0.8 * ln(1 + stars_gained) DESC, id LIMIT ?`,
          ).bind(LIST_LIMIT)
        : env.DB.prepare(
            `SELECT id, topics, votes FROM papers WHERE fresh_at >= ? ORDER BY hot DESC, fresh_at DESC, id LIMIT ?`,
          ).bind(isoTime(tab === 'today' ? -48 * 3600 : -7 * 24 * 3600), LIST_LIMIT)
    const { results } = await statement.all<{ id: string; topics: string; votes: number }>()
    return results.map((r) => ({ ...r, topics: JSON.parse(r.topics) }))
  })
}

export async function newFeed(c: Context<App>) {
  const input = check(
    z.object({ tab: z.enum(['today', 'week', 'rising']).default('today'), topic: topicFilter, cursor: cursorField }),
    c.req.query(),
  )
  const cursor = decodeCursor(input.cursor, z.object({ o: z.number().int().min(0), id: z.string() }))
  const ranked = await rankedList(c.env, input.tab)
  let order = ranked
  let early = new Set<string>()
  if (input.topic) order = ranked.filter((e) => e.topics.includes(input.topic))
  else if (input.tab !== 'rising') ({ order, early } = mixTop(ranked))

  // Continue after the last paper seen, even when the list was rebuilt in the meantime.
  const seen = cursor ? order.findIndex((e) => e.id === cursor.id) : -1
  const start = seen >= 0 ? seen + 1 : (cursor?.o ?? 0)
  const page = order.slice(start, start + PAGE)
  const papers = await loadPapers(c.env.DB, page.map((e) => e.id))
  const entries = new Map(page.map((e) => [e.id, e]))
  const items = papers.map((p) => {
    const entry = entries.get(p.id)
    if (early.has(p.id)) return { ...p, reason: `Early pick: new in ${topicLabel(p.topics[0] ?? '')}` }
    if (input.tab === 'rising' && entry) {
      const gains = [
        entry.votes ? plural(entry.votes, 'new vote') : '',
        p.stars_gained ? plural(p.stars_gained, 'new star') : '',
      ].filter(Boolean)
      if (gains.length) return { ...p, reason: `${gains.join(', ')} this week` }
    }
    return p
  })
  const end = start + page.length
  const last = page.at(-1)
  c.header('Cache-Control', 'public, max-age=60')
  return c.json({ items, next_cursor: last && end < order.length ? encodeCursor({ o: end, id: last.id }) : null })
}

export async function videoFeed(c: Context<App>) {
  const { topic, cursor } = check(z.object({ topic: topicFilter, cursor: cursorField }), c.req.query())
  const after = decodeCursor(cursor, z.object({ at: z.string(), id: z.string() }))
  const where = [`v.status = 'published'`]
  const values: string[] = []
  if (after) {
    where.push('v.published_at <= ? AND (v.published_at, v.id) < (?, ?)')
    values.push(after.at, after.at, after.id)
  }
  if (topic) {
    where.push('EXISTS (SELECT 1 FROM json_each(p.topics) t WHERE t.value = ?)')
    values.push(topic)
  }
  const { results } = await c.env.DB.prepare(
    `SELECT ${PAPER_COLUMNS} FROM videos v JOIN papers p ON p.id = v.paper_id
     WHERE ${where.join(' AND ')} ORDER BY v.published_at DESC, v.id DESC LIMIT ?`,
  )
    .bind(...values, PAGE + 1)
    .all<PaperRow>()
  const items = results.slice(0, PAGE).map((row) => toPaper(row))
  const last = items.at(-1)?.video
  c.header('Cache-Control', 'public, max-age=60')
  return c.json({
    items,
    next_cursor: results.length > PAGE && last ? encodeCursor({ at: last.published_at, id: last.id }) : null,
  })
}

type CandidateRow = PaperRow & { embedding: string | null; starts: number; finishes: number }

async function buildCandidates(env: Env): Promise<string> {
  const columns = `${PAPER_COLUMNS}, p.embedding, p.starts, p.finishes`
  const cards = `SELECT ${columns} FROM papers p LEFT JOIN videos v ON v.id = p.video_id WHERE p.video_id IS NULL`
  const [videos, hot, recent] = await env.DB.batch<CandidateRow>([
    env.DB.prepare(
      `SELECT ${columns} FROM videos v JOIN papers p ON p.id = v.paper_id
       WHERE v.status = 'published' ORDER BY v.published_at DESC, v.id DESC LIMIT ?`,
    ).bind(CANDIDATE_VIDEOS),
    env.DB.prepare(`${cards} AND p.hot > 0 ORDER BY p.hot DESC LIMIT ?`).bind(CANDIDATES),
    env.DB.prepare(`${cards} AND p.hot = 0 ORDER BY p.fresh_at DESC LIMIT ?`).bind(CANDIDATES),
  ])
  const rows = [videos, hot, recent].flatMap((part) => part?.results ?? []).slice(0, CANDIDATES)
  const items = rows.map((row) => ({
    ...toPaper(row),
    embedding: row.embedding,
    // How often viewers finish it. The added numbers keep one early viewer from deciding everything.
    quality: Math.min(1, Math.round((100 * (row.finishes + 2)) / (row.starts + 5)) / 100),
  }))
  return JSON.stringify({ generated_at: isoTime(), dim: 384, items })
}

export async function candidates(c: Context<App>) {
  const stored = await c.env.MEDIA.get(CANDIDATES_KEY)
  const headers = { 'Content-Type': 'application/json', 'Cache-Control': 'public, max-age=60' }
  if (stored && isFresh(stored.uploaded)) {
    if (c.req.header('if-none-match')?.includes(stored.etag)) {
      await stored.body.cancel()
      return c.body(null, 304, { ...headers, ETag: stored.httpEtag })
    }
    return c.body(stored.body, 200, { ...headers, ETag: stored.httpEtag })
  }
  await stored?.body.cancel()
  const body = await buildCandidates(c.env)
  const saved = await c.env.MEDIA.put(CANDIDATES_KEY, body)
  return c.body(body, 200, { ...headers, ...(saved && { ETag: saved.httpEtag }) })
}
