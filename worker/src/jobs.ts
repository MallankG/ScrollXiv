import type { Context } from 'hono'
import { z } from 'zod'
import type { App } from './env.ts'
import { ApiError, isoTime, notFound, readJson } from './http.ts'
import { findPaper, lookupFailed } from './huggingface.ts'
import { dateField, idField } from './papers.ts'
import { TOP_PRIORITY } from './score.ts'

export const MAX_ATTEMPTS = 3
const worker = z.string().trim().min(1).max(200)
const lease = z.number().int().min(10).max(6 * 3600).default(1800)

type JobRow = {
  id: string
  kind: string
  paper_id: string
  payload: string
  priority: number
  attempts: number
  locked_until: string
  created_at: string
}

export async function claimJob(c: Context<App>) {
  const input = await readJson(c, z.object({ worker, lease_seconds: lease }), 10_000)
  const now = isoTime()
  const db = c.env.DB
  const [, claimed] = await db.batch<JobRow>([
    db
      .prepare(
        `UPDATE jobs SET status = 'failed', error = coalesce(error, 'The worker stopped responding'), locked_until = NULL, updated_at = ?1
         WHERE status = 'running' AND locked_until < ?1 AND attempts >= ?2`,
      )
      .bind(now, MAX_ATTEMPTS),
    // One statement picks and locks the job, so two workers can never get the same one.
    db
      .prepare(
        `UPDATE jobs SET status = 'running', attempts = attempts + 1, locked_by = ?2, locked_until = ?3, run_after = NULL, updated_at = ?1
         WHERE id = (
           SELECT id FROM jobs
           WHERE (status = 'queued' AND (run_after IS NULL OR run_after <= ?1)) OR (status = 'running' AND locked_until < ?1)
           ORDER BY priority DESC, created_at LIMIT 1)
         RETURNING id, kind, paper_id, payload, priority, attempts, locked_until, created_at`,
      )
      .bind(now, input.worker, isoTime(input.lease_seconds)),
  ])
  const job = claimed?.results[0]
  return c.json({ job: job ? { ...job, payload: JSON.parse(job.payload) } : null })
}

/** Says why an update touched no row: the job does not exist, or another worker has it now. */
async function whyNot(c: Context<App>, id: string): Promise<ApiError> {
  const job = await c.env.DB.prepare('SELECT status FROM jobs WHERE id = ?').bind(id).first<{ status: string }>()
  return job ? new ApiError(409, 'lease_lost', `This worker does not hold the job, which is ${job.status}`) : notFound('Job')
}

export async function heartbeat(c: Context<App>) {
  const input = await readJson(c, z.object({ worker, lease_seconds: lease }), 10_000)
  const id = c.req.param('id') ?? ''
  const until = isoTime(input.lease_seconds)
  const { meta } = await c.env.DB.prepare(
    `UPDATE jobs SET locked_until = ?, updated_at = ? WHERE id = ? AND locked_by = ? AND status = 'running'`,
  )
    .bind(until, isoTime(), id, input.worker)
    .run()
  if (!meta.changes) throw await whyNot(c, id)
  return c.json({ locked_until: until })
}

export async function failJob(c: Context<App>) {
  const input = await readJson(c, z.object({ worker, error: z.string(), retry_at: dateField.nullish(), permanent: z.boolean().optional() }), 200_000)
  const id = c.req.param('id') ?? ''
  const waiting = input.permanent ? null : (input.retry_at ?? null)
  const { results } = await c.env.DB.prepare(
    `UPDATE jobs SET status = CASE WHEN ?1 IS NULL AND (?7 OR attempts >= ?2) THEN 'failed' ELSE 'queued' END,
       attempts = CASE WHEN ?1 IS NULL THEN attempts ELSE attempts - 1 END,
       run_after = ?1, error = ?3, locked_until = NULL, locked_by = NULL, updated_at = ?4
     WHERE id = ?5 AND locked_by = ?6 AND status = 'running' RETURNING status, attempts`,
  )
    .bind(waiting, MAX_ATTEMPTS, input.error.slice(0, 4000), isoTime(), id, input.worker, input.permanent ? 1 : 0)
    .all<{ status: string; attempts: number }>()
  if (!results[0]) throw await whyNot(c, id)
  return c.json(results[0])
}

export async function listQueue(c: Context<App>) {
  const { results } = await c.env.DB.prepare(
    `SELECT j.id, j.kind, j.paper_id, p.title AS paper_title, j.priority, j.status, j.attempts, j.run_after, j.locked_until, j.locked_by,
       j.error, j.created_at, j.updated_at
     FROM jobs j LEFT JOIN papers p ON p.id = j.paper_id
     ORDER BY CASE j.status WHEN 'running' THEN 0 WHEN 'queued' THEN 1 ELSE 2 END,
       CASE WHEN j.status IN ('running', 'queued') THEN j.priority END DESC, j.updated_at DESC LIMIT 100`,
  ).all()
  return c.json({ items: results, next_cursor: null })
}

export async function addToQueue(c: Context<App>) {
  const { paper_id } = await readJson(c, z.object({ paper_id: idField }), 10_000)
  const found = await findPaper(c.env, paper_id)
  if (found === 'missing') throw notFound('Paper')
  if (found === 'failed') throw lookupFailed()
  const job = await c.env.DB.prepare(
    `INSERT INTO jobs (id, kind, paper_id, priority, created_at, updated_at) VALUES (?1, 'make_video', ?2, ?3, ?4, ?4)
     ON CONFLICT(paper_id, kind) WHERE status IN ('queued', 'running') DO UPDATE SET priority = excluded.priority, run_after = NULL
     RETURNING id, kind, paper_id, priority, status, attempts, created_at`,
  )
    .bind(crypto.randomUUID(), paper_id, TOP_PRIORITY, isoTime())
    .all()
  return c.json({ job: job.results[0] }, 201)
}
