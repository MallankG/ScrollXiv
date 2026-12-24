import type { Context } from 'hono'
import { z } from 'zod'
import { address, allowed, limit } from './auth.ts'
import type { App } from './env.ts'
import { check, dateOnly, decodeCursor, encodeCursor } from './http.ts'
import { findPaper, lookupFailed, searchHuggingFace } from './huggingface.ts'
import { idFromQuery } from './ids.ts'
import { loadPapers, PAPER_COLUMNS, toPaper, type Paper, type PaperRow } from './papers.ts'
import { TOPIC_IDS } from './topics.ts'

const PAGE = 20
const ENOUGH = 5
const MAX_WORDS = 12
const COMMON = new Set('a an and are as at by do does for from how in is it of on or the to what which with'.split(' '))

const flag = z.enum(['0', '1', '']).optional().transform((v) => v === '1')
const query = z.object({
  q: z.string().max(300).default(''),
  topic: z.enum(['', ...TOPIC_IDS]).default(''),
  has_video: flag,
  has_code: flag,
  since: z.union([z.literal(''), dateOnly]).default(''),
  sort: z.enum(['best', 'new', 'popular']).default('best'),
  cursor: z.string().max(200).optional(),
})
const cursorShape = z.object({ o: z.number().int().min(0).max(10_000) })

/** Letters and digits only, so nothing a viewer types can be read as search syntax. */
function words(text: string): string[] {
  const all = text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []
  const useful = all.filter((w) => !COMMON.has(w))
  return (useful.length ? useful : all).slice(0, MAX_WORDS)
}

/** Every word must appear. The last one may be unfinished. */
export function matchQuery(text: string): string | null {
  const list = words(text)
  return list.length ? list.map((w, i) => `"${w}"${i === list.length - 1 ? '*' : ''}`).join(' ') : null
}

export async function search(c: Context<App>) {
  await limit(c.env.RATE_IP, `search:${address(c)}`)
  const input = check(query, c.req.query())
  const { q, topic, has_video, has_code, since, sort } = input
  const offset = decodeCursor(input.cursor, cursorShape)?.o ?? 0
  const lookups = `lookup:${address(c)}`

  const id = idFromQuery(q)
  if (id) {
    const found = await findPaper(c.env, id, () => limit(c.env.RATE_STRICT, lookups))
    if (found === 'failed') throw lookupFailed()
    return c.json({ items: found === 'found' ? await loadPapers(c.env.DB, [id]) : [], next_cursor: null, source: 'id' })
  }

  const match = matchQuery(q)
  if (!match && !topic && !has_video && !has_code && !since) return c.json({ items: [], next_cursor: null, source: 'index' })

  const where: string[] = []
  const values: (string | number)[] = []
  if (match) {
    where.push('papers_search MATCH ?')
    values.push(match)
  }
  if (topic) {
    where.push('EXISTS (SELECT 1 FROM json_each(p.topics) t WHERE t.value = ?)')
    values.push(topic)
  }
  if (has_video) where.push('p.video_id IS NOT NULL')
  if (has_code) where.push('p.code_url IS NOT NULL')
  if (since) {
    where.push('p.published_at >= ?')
    values.push(since)
  }
  const order = {
    best: match ? 'bm25(papers_search, 10, 3, 1), p.hot DESC' : 'p.hot DESC',
    new: 'p.published_at DESC',
    popular: 'p.votes + p.likes + p.saves DESC, p.stars DESC',
  }[sort]
  const { results } = await c.env.DB.prepare(
    `SELECT ${PAPER_COLUMNS} FROM ${match ? 'papers_search JOIN papers p ON p.rowid = papers_search.rowid' : 'papers p'}
     LEFT JOIN videos v ON v.id = p.video_id WHERE ${where.join(' AND ')} ORDER BY ${order}, p.id LIMIT ? OFFSET ?`,
  )
    .bind(...values, PAGE + 1, offset)
    .all<PaperRow>()
  const items = results.slice(0, PAGE).map((row) => toPaper(row))
  const more = results.length > PAGE

  let source: 'index' | 'huggingface' = 'index'
  // Papers only known to Hugging Face never have a video from us.
  if (match && q.trim().length > 1 && !offset && items.length < ENOUGH && !has_video) {
    const have = new Set(items.map((p) => p.id))
    const ids = await searchHuggingFace(c.env, q.trim(), () => allowed(c.env.RATE_STRICT, lookups))
    const extra = (await loadPapers(c.env.DB, ids.filter((other) => !have.has(other)))).filter(
      (p) => (!topic || p.topics.includes(topic)) && (!has_code || p.code_url) && (!since || p.published_at >= since),
    )
    if (extra.length) {
      items.push(...extra)
      if (sort === 'new') items.sort((a, b) => b.published_at.localeCompare(a.published_at))
      if (sort === 'popular') items.sort((a, b) => popularity(b) - popularity(a))
      source = 'huggingface'
    }
  }
  c.header('Cache-Control', 'public, max-age=60')
  return c.json({ items, next_cursor: more ? encodeCursor({ o: offset + PAGE }) : null, source })
}

const popularity = (p: Paper) => p.votes + p.likes + p.saves

export async function suggest(c: Context<App>) {
  await limit(c.env.RATE_IP, `search:${address(c)}`)
  const { q } = check(query.pick({ q: true }), c.req.query())
  const list = q.toLowerCase().match(/[\p{L}\p{N}]+/gu)?.slice(0, MAX_WORDS) ?? []
  const last = list.pop()
  if (!last || q.trim().length < 2) return c.json({ items: [] })
  // The index holds word stems ("attent" for "attention"), so a half-typed word can be longer than its stem.
  // We search for shorter forms as well and then keep titles that really contain what was typed.
  const forms = [0, 1, 2, 3].map((cut) => last.slice(0, last.length - cut)).filter((w) => w === last || w.length > 3)
  const match = `title : (${[...list.map((w) => `"${w}"`), `(${forms.map((w) => `"${w}"*`).join(' OR ')})`].join(' AND ')})`
  const { results } = await c.env.DB.prepare(
    `SELECT p.id, p.title FROM papers_search JOIN papers p ON p.rowid = papers_search.rowid
     WHERE papers_search MATCH ? ORDER BY p.hot DESC, p.id LIMIT 50`,
  )
    .bind(match)
    .all<{ id: string; title: string }>()
  const items = results
    .filter((p) => (p.title.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []).some((w) => w.startsWith(last)))
    .slice(0, 8)
  c.header('Cache-Control', 'public, max-age=300')
  return c.json({ items })
}
