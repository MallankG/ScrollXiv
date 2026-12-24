import { dropCaches } from './cache.ts'
import type { Env } from './env.ts'
import { deleteUnused } from './files.ts'
import { isoTime } from './http.ts'
import { HOT, STARS_GAINED } from './score.ts'

const DAY = 24 * 3600
const KEEP_QUEUED = 20

/** Runs every hour. All the counting happens inside the database, because the worker only gets 10 ms of its own. */
export async function refresh(env: Env): Promise<{ papers_updated: number; jobs_added: number }> {
  const db = env.DB
  const now = isoTime()
  const results = await db.batch([
    // 1. Add new events to the totals. The settings row remembers where we stopped.
    db.prepare(
      `UPDATE papers SET starts = papers.starts + e.starts, finishes = papers.finishes + e.finishes
       FROM (SELECT paper_id, sum(kind = 'start') AS starts, sum(kind = 'finish') AS finishes FROM events
             WHERE id > coalesce((SELECT CAST(value AS INTEGER) FROM settings WHERE key = 'events_counted'), 0) AND kind IN ('start', 'finish')
             GROUP BY paper_id) e
       WHERE papers.id = e.paper_id`,
    ),
    db.prepare(
      `INSERT INTO settings (key, value) SELECT 'events_counted', max(id) FROM events HAVING max(id) IS NOT NULL
       ON CONFLICT(key) DO UPDATE SET value = excluded.value`,
    ),

    // 2. Scores. They drift down every hour, so only write a change of more than 5%.
    db.prepare(`UPDATE papers SET stars_gained = ${STARS_GAINED} WHERE stars > 0 AND stars_gained <> ${STARS_GAINED}`),
    db.prepare(
      `UPDATE papers SET hot = ${HOT} WHERE (hot > 0 OR votes + stars_gained + comments + likes + saves + requests > 0)
       AND (abs(hot - ${HOT}) > 0.05 * hot)`,
    ),

    // 3. Queue the most wanted papers that never had a video, or lost it to make room.
    db
      .prepare(
        `INSERT INTO jobs (id, kind, paper_id, priority, created_at, updated_at)
         SELECT lower(hex(randomblob(16))), 'make_video', id, min(requests + hot, 999), ?1, ?1 FROM (
           SELECT id, requests, hot FROM papers p WHERE hot > 0
             AND (fresh_at >= ?2 OR requests > 0)
             AND NOT EXISTS (SELECT 1 FROM videos v WHERE v.paper_id = p.id AND v.status <> 'evicted')
             AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.paper_id = p.id AND j.status = 'failed' AND j.updated_at > ?3)
           ORDER BY requests + hot DESC LIMIT ?4) WHERE true
         ON CONFLICT(paper_id, kind) WHERE status IN ('queued', 'running') DO UPDATE SET priority = excluded.priority
         WHERE status = 'queued' AND priority < 1000 AND abs(priority - excluded.priority) > 0.05 * priority`,
      )
      .bind(now, isoTime(-30 * DAY), isoTime(-7 * DAY), KEEP_QUEUED),
    // Yesterday's news must not fill the queue. Jobs that were tried or added by hand stay.
    db
      .prepare(
        `DELETE FROM jobs WHERE id IN (SELECT id FROM jobs WHERE status = 'queued' AND kind = 'make_video' AND attempts = 0 AND run_after IS NULL
           AND priority < 1000 ORDER BY priority DESC LIMIT -1 OFFSET ?)`,
      )
      .bind(2 * KEEP_QUEUED),

    // 4. Clean up. Event ids are in time order, so this reads only the events it deletes.
    db
      .prepare(
        `DELETE FROM events WHERE id < coalesce((SELECT id FROM events WHERE created_at >= ?1 ORDER BY id LIMIT 1), (SELECT max(id) + 1 FROM events))`,
      )
      .bind(isoTime(-90 * DAY)),
    db.prepare(`DELETE FROM paper_stats WHERE date < date('now', '-30 days')`),
    db.prepare('DELETE FROM search_cache WHERE expires_at < ?').bind(now),
  ])
  await deleteUnused(env)
  await removeOldPapers(env)
  await dropCaches(env)
  return { papers_updated: results[3]?.meta.changes ?? 0, jobs_added: results[4]?.meta.changes ?? 0 }
}

/** Once a day, removes papers added over a year ago that nobody reacted to and that never had a video. */
async function removeOldPapers(env: Env): Promise<void> {
  const db = env.DB
  const claimed = await db
    .prepare(
      `INSERT INTO settings (key, value) VALUES ('papers_cleaned', ?1)
       ON CONFLICT(key) DO UPDATE SET value = excluded.value WHERE value < ?2`,
    )
    .bind(isoTime(), isoTime(-DAY))
    .run()
  if (!claimed.meta.changes) return
  const { results } = await db
    .prepare(
      `SELECT id FROM papers p WHERE added_at < ? AND fresh_at < ? AND likes + saves + requests = 0
         AND NOT EXISTS (SELECT 1 FROM videos v WHERE v.paper_id = p.id) LIMIT 500`,
    )
    .bind(isoTime(-365 * DAY), isoTime(-365 * DAY))
    .all<{ id: string }>()
  if (!results.length) return
  const ids = JSON.stringify(results.map((r) => r.id))
  await db.batch(
    ['papers WHERE id', 'similar WHERE paper_id', 'paper_stats WHERE paper_id', 'jobs WHERE paper_id', 'reports WHERE paper_id'].map((what) =>
      db.prepare(`DELETE FROM ${what} IN (SELECT value FROM json_each(?))`).bind(ids),
    ),
  )
}
