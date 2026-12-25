import type { Context } from 'hono'
import { z } from 'zod'
import { address, hashDevice, limit } from './auth.ts'
import type { App } from './env.ts'
import { check, isoTime, notFound, readJson } from './http.ts'
import { findPaper, lookupFailed } from './huggingface.ts'
import { idField, loadPapers, PAPER_COLUMNS, toPaper, validId, type PaperRow } from './papers.ts'

const device = z.uuid()
const EVENT_KINDS = ['impression', 'start', 'half', 'finish', 'skip', 'open_paper', 'open_sources', 'share', 'not_interested'] as const

export async function getPapers(c: Context<App>) {
  const { ids } = check(z.object({ ids: z.string().max(3000) }), c.req.query())
  const list = check(z.array(idField).max(50, 'at most 50 ids'), ids.split(',').filter(Boolean))
  return c.json({ items: await loadPapers(c.env.DB, [...new Set(list)]), next_cursor: null })
}

export async function getPaper(c: Context<App>) {
  const id = validId(c.req.param('id') ?? '')
  const found = await findPaper(c.env, id, () => limit(c.env.RATE_STRICT, `lookup:${address(c)}`))
  if (found === 'missing') throw notFound('Paper')
  if (found === 'failed') throw lookupFailed()
  type DetailRow = PaperRow & { abstract: string; license: string | null; timeline: string | null }
  const [paper, similar] = await c.env.DB.batch<DetailRow>([
    c.env.DB.prepare(
      `SELECT ${PAPER_COLUMNS}, p.abstract, p.license, v.timeline FROM papers p LEFT JOIN videos v ON v.id = p.video_id WHERE p.id = ?`,
    ).bind(id),
    c.env.DB.prepare(
      `SELECT ${PAPER_COLUMNS} FROM similar s JOIN papers p ON p.id = s.similar_id LEFT JOIN videos v ON v.id = p.video_id
       WHERE s.paper_id = ? ORDER BY s.score DESC LIMIT 12`,
    ).bind(id),
  ])
  const row = paper?.results[0]
  if (!row) throw notFound('Paper')
  c.header('Cache-Control', 'public, max-age=60')
  return c.json({
    ...toPaper(row, Infinity),
    abstract: row.abstract,
    license: row.license,
    arxiv_url: `https://arxiv.org/abs/${id}`,
    timeline: row.timeline ? JSON.parse(row.timeline) : [],
    similar: similar?.results.map((r) => toPaper(r)) ?? [],
  })
}

export async function react(c: Context<App>) {
  const id = validId(c.req.param('id') ?? '')
  const input = await readJson(c, z.object({ device, kind: z.enum(['like', 'save', 'request']), on: z.boolean() }), 1000)
  const who = await hashDevice(c.env, input.device)
  await limit(c.env.RATE_IP, `write:${address(c)}`)
  await limit(c.env.RATE_DEVICE, `react:${who}`)
  const db = c.env.DB
  const column = `${input.kind}s`
  const theirs = 'SELECT 1 FROM reactions WHERE paper_id = ?1 AND device = ?2 AND kind = ?3'
  // The count changes only when the reaction does. A batch is one transaction, so repeats count once.
  const [, , totals] = await db.batch<{ likes: number; saves: number; requests: number }>([
    ...(input.on
      ? [
          db.prepare(`UPDATE papers SET ${column} = ${column} + 1 WHERE id = ?1 AND NOT EXISTS (${theirs})`).bind(id, who, input.kind),
          db
            .prepare(
              `INSERT INTO reactions (paper_id, device, kind, created_at) SELECT id, ?2, ?3, ?4 FROM papers WHERE id = ?1
               ON CONFLICT DO NOTHING`,
            )
            .bind(id, who, input.kind, isoTime()),
        ]
      : [
          db.prepare(`UPDATE papers SET ${column} = max(0, ${column} - 1) WHERE id = ?1 AND EXISTS (${theirs})`).bind(id, who, input.kind),
          db.prepare('DELETE FROM reactions WHERE paper_id = ? AND device = ? AND kind = ?').bind(id, who, input.kind),
        ]),
    db.prepare('SELECT likes, saves, requests FROM papers WHERE id = ?').bind(id),
  ])
  if (!totals?.results[0]) throw notFound('Paper')
  return c.json(totals.results[0])
}

const reportIn = z.object({
  reason: z.enum(['wrong', 'unreadable', 'copyright', 'other']),
  details: z.string().trim().max(2000).default(''),
})

export async function report(c: Context<App>) {
  const id = validId(c.req.param('id') ?? '')
  const { reason, details } = await readJson(c, reportIn, 10_000)
  await limit(c.env.RATE_STRICT, `report:${address(c)}`)
  // At most 50 open reports per paper, so nobody can fill the database with them.
  const [paper] = await c.env.DB.batch([
    c.env.DB.prepare('SELECT 1 FROM papers WHERE id = ?').bind(id),
    c.env.DB.prepare(
      `INSERT INTO reports (paper_id, reason, details, created_at) SELECT id, ?2, ?3, ?4 FROM papers WHERE id = ?1
       AND (SELECT count(*) FROM reports WHERE paper_id = ?1 AND resolved_at IS NULL) < 50`,
    ).bind(id, reason, details, isoTime()),
  ])
  if (!paper?.results.length) throw notFound('Paper')
  return c.json({ ok: true }, 201)
}

const eventsIn = z.object({
  device,
  events: z
    .array(z.object({ paper_id: idField, kind: z.enum(EVENT_KINDS), seconds: z.number().min(0).max(36_000).nullish() }))
    .min(1)
    .max(50),
})

export async function addEvents(c: Context<App>) {
  const input = await readJson(c, eventsIn, 20_000)
  const who = await hashDevice(c.env, input.device)
  await limit(c.env.RATE_IP, `write:${address(c)}`)
  await limit(c.env.RATE_DEVICE, `events:${who}`)
  const { meta } = await c.env.DB.prepare(
    `INSERT INTO events (device, paper_id, kind, seconds, created_at)
     SELECT ?, p.id, value->>'kind', value->>'seconds', ? FROM json_each(?) j JOIN papers p ON p.id = j.value->>'paper_id' ORDER BY j.key`,
  )
    .bind(who, isoTime(), JSON.stringify(input.events))
    .run()
  return c.json({ saved: meta.changes }, 202)
}

export async function listReports(c: Context<App>) {
  const { results } = await c.env.DB.prepare(
    `SELECT r.*, p.title AS paper_title, p.video_id FROM reports r LEFT JOIN papers p ON p.id = r.paper_id
     ORDER BY r.resolved_at IS NOT NULL, r.id DESC LIMIT 100`,
  ).all()
  return c.json({ items: results, next_cursor: null })
}

export async function resolveReport(c: Context<App>) {
  const { results } = await c.env.DB.prepare(
    'UPDATE reports SET resolved_at = coalesce(resolved_at, ?) WHERE id = ? RETURNING id, resolved_at',
  )
    .bind(isoTime(), c.req.param('id') ?? '')
    .all()
  if (!results[0]) throw notFound('Report')
  return c.json(results[0])
}
