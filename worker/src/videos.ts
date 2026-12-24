import type { Context } from 'hono'
import { z } from 'zod'
import { dropCaches } from './cache.ts'
import type { App, Env } from './env.ts'
import { MEDIA_KEY } from './files.ts'
import { ApiError, isoTime, notFound, readJson } from './http.ts'
import { idField, toVideo } from './papers.ts'
import { TOP_PRIORITY } from './score.ts'

const record = z.record(z.string(), z.unknown())
const seconds = z.number().min(0).max(3600)

const timelineEntry = z.object({
  beat: z.string().max(40),
  scene: z.string().max(40),
  start: seconds,
  end: seconds,
  say: z.string().max(2000),
  sources: z
    .array(
      z.object({
        id: z.string().max(100),
        section: z.string().max(500),
        text: z.string().max(20_000).transform((t) => t.slice(0, 300)),
      }),
    )
    .max(20)
    .default([]),
})

const mediaKey = (extension: string) =>
  z.string().refine((key) => MEDIA_KEY.test(key) && key.endsWith(extension), `must look like <32 hex characters>${extension}`)

const videoIn = z.object({
  job_id: z.string().max(100).nullish(),
  worker: z.string().max(200).nullish(),
  paper_id: idField,
  title: z.string().trim().min(1).max(300),
  takeaway: z.string().max(1000),
  video_key: mediaKey('.mp4'),
  thumbnail_key: mediaKey('.jpg'),
  captions_key: mediaKey('.vtt'),
  duration: z.number().positive().max(3600),
  width: z.number().int().min(1).max(10_000),
  height: z.number().int().min(1).max(10_000),
  storyboard: record,
  timeline: z.array(timelineEntry).max(500),
  scenes: z.array(record).max(100),
  model: z.string().max(300),
  prompt_version: z.string().max(100),
})

/** Publishes a waiting video. Safe to run twice, and two approvals at once leave one published video. */
function publishStatements(db: D1Database, videoId: string, paperId: string) {
  const now = isoTime()
  return [
    db
      .prepare(
        `UPDATE videos SET status = 'replaced' WHERE paper_id = ?1 AND status = 'published'
         AND EXISTS (SELECT 1 FROM videos WHERE id = ?2 AND status = 'needs_review')`,
      )
      .bind(paperId, videoId),
    db.prepare(`UPDATE videos SET status = 'published', published_at = ? WHERE id = ? AND status = 'needs_review'`).bind(now, videoId),
    db
      .prepare(`UPDATE papers SET video_id = ?1 WHERE id = ?2 AND EXISTS (SELECT 1 FROM videos WHERE id = ?1 AND status = 'published')`)
      .bind(videoId, paperId),
  ]
}

export async function addVideo(c: Context<App>) {
  const input = await readJson(c, videoIn, 1.5e6)
  const db = c.env.DB
  const keys = JSON.stringify([input.video_key, input.thumbnail_key, input.captions_key])
  const [paper, job, files] = await Promise.all([
    db.prepare('SELECT id FROM papers WHERE id = ?').bind(input.paper_id).first(),
    input.job_id ? db.prepare('SELECT id FROM jobs WHERE id = ? AND paper_id = ?').bind(input.job_id, input.paper_id).first() : null,
    db
      .prepare('SELECT count(*) AS n, sum(bytes) AS bytes FROM media WHERE key IN (SELECT value FROM json_each(?))')
      .bind(keys)
      .first<{ n: number; bytes: number }>(),
  ])
  if (!paper) throw notFound('Paper')
  if (input.job_id && !job) throw new ApiError(400, 'bad_job', 'There is no such job for this paper')
  if (files?.n !== 3) throw new ApiError(409, 'missing_media', 'Upload the video, thumbnail and captions first')

  // Sending the same video twice, for example after a lost reply, must not create it twice.
  const id = crypto.randomUUID()
  const inserted = await db
    .prepare(
      `INSERT INTO videos (id, paper_id, status, title, takeaway, video_key, thumbnail_key, captions_key, duration, width, height, bytes,
         storyboard, timeline, scenes, model, prompt_version, created_at)
       SELECT ?1, ?2, 'needs_review', ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15, ?16, ?17
       WHERE NOT EXISTS (SELECT 1 FROM videos WHERE paper_id = ?2 AND video_key = ?5)`,
    )
    .bind(
      id,
      input.paper_id,
      input.title,
      input.takeaway,
      input.video_key,
      input.thumbnail_key,
      input.captions_key,
      input.duration,
      input.width,
      input.height,
      files.bytes,
      JSON.stringify(input.storyboard),
      JSON.stringify(input.timeline),
      JSON.stringify(input.scenes),
      input.model,
      input.prompt_version,
      isoTime(),
    )
    .run()
  const isNew = inserted.meta.changes > 0

  const statements = isNew && c.env.AUTO_PUBLISH === 'true' ? publishStatements(db, id, input.paper_id) : []
  // The work is done even when the lease ran out while rendering.
  if (input.job_id) {
    statements.push(
      db
        .prepare(`UPDATE jobs SET status = 'done', locked_until = NULL, error = NULL, updated_at = ? WHERE id = ?`)
        .bind(isoTime(), input.job_id),
    )
  }
  if (statements.length) await db.batch(statements)
  if (isNew && c.env.AUTO_PUBLISH === 'true') await dropCaches(c.env)

  const saved = await db
    .prepare('SELECT id, status FROM videos WHERE paper_id = ? AND video_key = ?')
    .bind(input.paper_id, input.video_key)
    .first<{ id: string; status: string }>()
  return c.json(saved, isNew ? 201 : 200)
}

type ReviewRow = {
  id: string
  paper_id: string
  paper_title: string
  status: string
  title: string
  takeaway: string
  video_key: string
  thumbnail_key: string
  captions_key: string
  duration: number
  width: number
  height: number
  published_at: string
  storyboard: string
  timeline: string
  scenes: string
  model: string
  prompt_version: string
  review_note: string | null
  created_at: string
}

export async function listReview(c: Context<App>) {
  const { results } = await c.env.DB.prepare(
    `SELECT v.*, p.title AS paper_title FROM videos v JOIN papers p ON p.id = v.paper_id
     WHERE v.status = 'needs_review' ORDER BY v.created_at LIMIT 20`,
  ).all<ReviewRow>()
  const items = results.map((v) => ({
    ...toVideo({
      id: v.id,
      title: v.title,
      takeaway: v.takeaway,
      video_key: v.video_key,
      thumbnail_key: v.thumbnail_key,
      captions_key: v.captions_key,
      duration: v.duration,
      width: v.width,
      height: v.height,
      published_at: v.published_at,
    }),
    paper_id: v.paper_id,
    paper_title: v.paper_title,
    status: v.status,
    storyboard: JSON.parse(v.storyboard),
    timeline: JSON.parse(v.timeline),
    scenes: JSON.parse(v.scenes),
    model: v.model,
    prompt_version: v.prompt_version,
    review_note: v.review_note,
    created_at: v.created_at,
  }))
  return c.json({ items, next_cursor: null })
}

type VideoState = { id: string; paper_id: string; status: string; storyboard: string }

async function findVideo(env: Env, id: string | undefined): Promise<VideoState> {
  const video = await env.DB.prepare('SELECT id, paper_id, status, storyboard FROM videos WHERE id = ?')
    .bind(id ?? '')
    .first<VideoState>()
  if (!video) throw notFound('Video')
  return video
}

export async function approve(c: Context<App>) {
  const video = await findVideo(c.env, c.req.param('id'))
  await c.env.DB.batch(publishStatements(c.env.DB, video.id, video.paper_id))
  const { status } = await findVideo(c.env, video.id)
  if (status !== 'published') throw new ApiError(409, 'not_waiting', `This video is ${status}`)
  await dropCaches(c.env)
  return c.json({ id: video.id, paper_id: video.paper_id, status })
}

/** Also takes down a video that is already published. */
export async function reject(c: Context<App>) {
  const { note } = await readJson(c, z.object({ note: z.string().trim().max(2000).default('') }), 20_000)
  const video = await findVideo(c.env, c.req.param('id'))
  await c.env.DB.batch([
    c.env.DB.prepare('UPDATE papers SET video_id = NULL WHERE video_id = ?').bind(video.id),
    c.env.DB.prepare(
      `UPDATE videos SET status = 'rejected', review_note = ? WHERE id = ? AND status IN ('needs_review', 'published', 'rejected')`,
    ).bind(note, video.id),
  ])
  const { status } = await findVideo(c.env, video.id)
  if (status !== 'rejected') throw new ApiError(409, 'not_waiting', `This video is ${status}`)
  if (video.status === 'published') await dropCaches(c.env)
  return c.json({ id: video.id, paper_id: video.paper_id, status })
}

export async function redoScene(c: Context<App>) {
  const { note } = await readJson(c, z.object({ note: z.string().trim().max(2000).default('') }), 20_000)
  const video = await findVideo(c.env, c.req.param('id'))
  const scene = c.req.param('scene') ?? ''
  const storyboard = JSON.parse(video.storyboard) as { scenes?: { id?: string }[] }
  if (!Array.isArray(storyboard.scenes) || !storyboard.scenes.some((s) => s.id === scene)) throw notFound('Scene')
  const id = crypto.randomUUID()
  const added = await c.env.DB.prepare(
    `INSERT INTO jobs (id, kind, paper_id, payload, priority, created_at, updated_at) VALUES (?, 'redo_scene', ?, ?, ?, ?, ?)
     ON CONFLICT DO NOTHING`,
  )
    .bind(id, video.paper_id, JSON.stringify({ video_id: video.id, scene, note, storyboard }), TOP_PRIORITY, isoTime(), isoTime())
    .run()
  if (!added.meta.changes) throw new ApiError(409, 'already_queued', 'A scene of this paper is already being redone')
  return c.json({ job_id: id }, 201)
}
