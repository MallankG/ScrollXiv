import type { Context } from 'hono'
import { CANDIDATES_KEY } from './cache.ts'
import type { App, Env } from './env.ts'
import { ApiError, isoTime, notFound } from './http.ts'

const TYPES = {
  mp4: { type: 'video/mp4', max: 95e6 }, // Cloudflare's free plan accepts bodies up to 100 MB
  jpg: { type: 'image/jpeg', max: 5e6 },
  vtt: { type: 'text/vtt; charset=utf-8', max: 1e6 },
}

export const MEDIA_KEY = /^[0-9a-f]{32}\.(mp4|jpg|vtt)$/

const kindOf = (key: string) => TYPES[MEDIA_KEY.exec(key)?.[1] as keyof typeof TYPES]

type ByteRange = { offset: number; length: number }

/** 'all' means the header is missing or not understood, which the HTTP standard says to ignore. */
export function parseRange(header: string | undefined, size: number): ByteRange | 'all' | 'unsatisfiable' {
  const match = /^bytes=(\d*)-(\d*)$/i.exec(header?.trim() ?? '')
  if (!match || (!match[1] && !match[2])) return 'all'
  if (!match[1]) {
    const length = Math.min(Number(match[2]), size)
    return length > 0 ? { offset: size - length, length } : 'unsatisfiable'
  }
  const start = Number(match[1])
  const end = match[2] ? Number(match[2]) : Infinity
  if (end < start) return 'all'
  if (start >= size) return 'unsatisfiable'
  return { offset: start, length: Math.min(end, size - 1) - start + 1 }
}

const strip = (etag: string) => etag.trim().replace(/^W\//, '')

export async function getMedia(c: Context<App>) {
  const key = c.req.param('key') ?? ''
  const kind = kindOf(key)
  if (!kind) throw notFound('File')
  const ifNoneMatch = c.req.header('if-none-match')
  const range = c.req.header('range')
  const headOnly = c.req.method === 'HEAD'

  // The size and tag are needed before we can answer these. A plain request needs only one read.
  const head = headOnly || range || ifNoneMatch ? await c.env.MEDIA.head(key) : null
  if ((headOnly || range || ifNoneMatch) && !head) throw notFound('File')

  const headers = new Headers({
    'Content-Type': kind.type,
    'Accept-Ranges': 'bytes',
    'Cache-Control': 'public, max-age=31536000, immutable',
  })
  if (head) {
    headers.set('ETag', head.httpEtag)
    const tags = ifNoneMatch?.split(',').map(strip) ?? []
    if (tags.includes('*') || tags.includes(head.httpEtag)) return new Response(null, { status: 304, headers })

    const ifRange = c.req.header('if-range')
    const part = !headOnly && (!ifRange || ifRange.trim() === head.httpEtag) ? parseRange(range, head.size) : 'all'
    if (part === 'unsatisfiable') {
      return new Response(null, { status: 416, headers: { 'Content-Range': `bytes */${head.size}`, 'Accept-Ranges': 'bytes' } })
    }
    if (part !== 'all') {
      const object = await c.env.MEDIA.get(key, { range: part })
      if (!object) throw notFound('File')
      headers.set('Content-Range', `bytes ${part.offset}-${part.offset + part.length - 1}/${head.size}`)
      headers.set('Content-Length', String(part.length))
      return new Response(object.body, { status: 206, headers })
    }
    if (headOnly) {
      headers.set('Content-Length', String(head.size))
      return new Response(null, { headers })
    }
  }
  const object = await c.env.MEDIA.get(key)
  if (!object) throw notFound('File')
  headers.set('ETag', object.httpEtag)
  headers.set('Content-Length', String(object.size))
  return new Response(object.body, { headers })
}

export async function putMedia(c: Context<App>) {
  const key = c.req.param('key') ?? ''
  const kind = kindOf(key)
  if (!kind) throw new ApiError(400, 'bad_key', 'The key must look like <32 hex characters>.mp4, .jpg or .vtt')
  const header = c.req.header('content-length')
  if (!header) throw new ApiError(411, 'length_required', 'Content-Length is required')
  const size = Number(header)
  if (!Number.isInteger(size) || size < 1 || !c.req.raw.body) throw new ApiError(400, 'bad_request', 'The file is empty')
  if (size > kind.max) throw new ApiError(413, 'too_large', `This file may be at most ${kind.max} bytes`)

  const { DB, MEDIA } = c.env
  const [row, stored] = await Promise.all([DB.prepare('SELECT bytes FROM media WHERE key = ?').bind(key).first(), MEDIA.head(key)])
  if (row && stored) {
    // The name is a hash of the content, so this is a repeated upload. The new date keeps the cleanup away.
    await DB.prepare('UPDATE media SET created_at = ? WHERE key = ?').bind(isoTime(), key).run()
    return c.json({ key, bytes: stored.size, url: `/media/${key}` })
  }

  const max = Number(c.env.MAX_STORAGE_BYTES) || 8e9
  const used = (await DB.prepare('SELECT coalesce(sum(bytes), 0) AS n FROM media WHERE key <> ?').bind(key).first<{ n: number }>())?.n ?? 0
  if (used + size > max) await makeRoom(c.env, used + size - max)

  // Reserves the space in one statement, so two uploads at once cannot both take the last of it.
  const reserved = await DB.prepare(
    `INSERT INTO media (key, bytes, content_type, created_at)
     SELECT ?1, ?2, ?3, ?4 WHERE (SELECT coalesce(sum(bytes), 0) FROM media WHERE key <> ?1) + ?2 <= ?5
     ON CONFLICT(key) DO UPDATE SET bytes = excluded.bytes, created_at = excluded.created_at`,
  )
    .bind(key, size, kind.type, isoTime(), max)
    .run()
  if (!reserved.meta.changes) throw storageFull()

  try {
    const object = await MEDIA.put(key, c.req.raw.body, { httpMetadata: { contentType: kind.type } })
    if (object.size !== size) throw new ApiError(400, 'bad_length', 'The body does not match Content-Length')
  } catch (error) {
    await MEDIA.delete(key)
    await DB.prepare('DELETE FROM media WHERE key = ?').bind(key).run()
    throw error
  }
  return c.json({ key, bytes: size, url: `/media/${key}` }, 201)
}

const storageFull = () => new ApiError(507, 'storage_full', 'The storage limit is reached and nothing old enough can be removed')

/** Removes the least-watched published videos of papers older than 30 days, or nothing when that is not enough. */
async function makeRoom(env: Env, needed: number): Promise<void> {
  const { results } = await env.DB.prepare(
    `SELECT v.id, v.bytes, v.video_key, v.thumbnail_key, v.captions_key FROM videos v JOIN papers p ON p.id = v.paper_id
     WHERE v.status = 'published' AND p.fresh_at < ? ORDER BY p.starts, v.published_at LIMIT 500`,
  )
    .bind(isoTime(-30 * 24 * 3600))
    .all<{ id: string; bytes: number; video_key: string; thumbnail_key: string; captions_key: string }>()
  const evicted: typeof results = []
  let freed = 0
  for (const video of results) {
    if (freed >= needed) break
    evicted.push(video)
    freed += video.bytes
  }
  if (freed < needed) throw storageFull()

  const ids = JSON.stringify(evicted.map((v) => v.id))
  await env.DB.batch([
    env.DB.prepare(`UPDATE papers SET video_id = NULL WHERE video_id IN (SELECT value FROM json_each(?))`).bind(ids),
    env.DB.prepare(`UPDATE videos SET status = 'evicted' WHERE id IN (SELECT value FROM json_each(?))`).bind(ids),
  ])
  await deleteUnused(env, evicted.flatMap((v) => [v.video_key, v.thumbnail_key, v.captions_key]))
  await env.MEDIA.delete(CANDIDATES_KEY)
}

const IN_USE = ['video_key', 'thumbnail_key', 'captions_key']
  .map((column) => `SELECT ${column} FROM videos WHERE status IN ('published', 'needs_review')`)
  .join(' UNION ')

/** Deletes files that no published or waiting video needs. Without `keys` it looks at all files older than a day. */
export async function deleteUnused(env: Env, keys?: string[]): Promise<void> {
  const { results } = await env.DB.prepare(
    `SELECT key FROM media WHERE ${keys ? 'key IN (SELECT value FROM json_each(?))' : 'created_at < ?'} AND key NOT IN (${IN_USE}) LIMIT 1000`,
  )
    .bind(keys ? JSON.stringify(keys) : isoTime(-24 * 3600))
    .all<{ key: string }>()
  if (!results.length) return
  const unused = results.map((r) => r.key)
  await env.MEDIA.delete(unused)
  await env.DB.prepare('DELETE FROM media WHERE key IN (SELECT value FROM json_each(?))').bind(JSON.stringify(unused)).run()
}
