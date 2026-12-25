import { env } from 'cloudflare:workers'
import { describe, expect, it } from 'vitest'
import { parseRange } from '../src/files.ts'
import { addPapers, addVideo, ADMIN, call, hoursAgo, json, paper, post, publishVideo, refreshNow, upload, WORKER } from './helpers.ts'

const KEY = `${'a'.repeat(32)}.mp4`
const TEXT = '0123456789'
const get = (headers: Record<string, string> = {}, method = 'GET') => call(`/media/${KEY}`, { method, headers })

describe('GET /media', () => {
  it('sends the whole file with caching headers', async () => {
    await upload(KEY, TEXT)
    const response = await get()
    expect(response.status).toBe(200)
    expect(await response.text()).toBe(TEXT)
    expect(Object.fromEntries(response.headers)).toMatchObject({
      'content-type': 'video/mp4',
      'content-length': '10',
      'accept-ranges': 'bytes',
      'cache-control': 'public, max-age=31536000, immutable',
      'x-content-type-options': 'nosniff',
      etag: expect.stringMatching(/^"[0-9a-f]+"$/),
    })
  })

  it.each([
    ['bytes=0-3', '0123', 'bytes 0-3/10'],
    ['bytes=0-', TEXT, 'bytes 0-9/10'],
    ['bytes=4-', '456789', 'bytes 4-9/10'],
    ['bytes=9-9', '9', 'bytes 9-9/10'],
    ['bytes=5-999', '56789', 'bytes 5-9/10'],
    ['bytes=-3', '789', 'bytes 7-9/10'],
    ['bytes=-999', TEXT, 'bytes 0-9/10'],
  ])('answers %s with part of the file', async (range, text, contentRange) => {
    await upload(KEY, TEXT)
    const response = await get({ Range: range })
    expect(response.status).toBe(206)
    expect(await response.text()).toBe(text)
    expect(response.headers.get('content-range')).toBe(contentRange)
    expect(response.headers.get('content-length')).toBe(String(text.length))
  })

  it.each(['bytes=10-', 'bytes=10-20', 'bytes=-0', 'bytes=99999999999999999999-'])('answers %s with 416', async (range) => {
    await upload(KEY, TEXT)
    const response = await get({ Range: range })
    expect(response.status).toBe(416)
    expect(response.headers.get('content-range')).toBe('bytes */10')
    expect(await response.text()).toBe('')
  })

  it.each(['bytes=5-2', 'bytes=-', 'bytes=a-b', 'items=0-3', 'bytes=0-1,4-5', 'bytes 0-3'])('ignores %s and sends everything', async (range) => {
    await upload(KEY, TEXT)
    const response = await get({ Range: range })
    expect(response.status).toBe(200)
    expect(await response.text()).toBe(TEXT)
  })

  it('answers 304 when the browser has the file, also with a range', async () => {
    await upload(KEY, TEXT)
    const etag = (await get({}, 'HEAD')).headers.get('etag') ?? ''
    for (const tag of [etag, `W/${etag}`, `"other", ${etag}`, '*']) {
      const response = await get({ 'If-None-Match': tag, Range: 'bytes=0-3' })
      expect(response.status, tag).toBe(304)
      expect(response.headers.get('etag')).toBe(etag)
      expect(await response.text()).toBe('')
    }
    expect((await get({ 'If-None-Match': '"other"' })).status).toBe(200)
  })

  it('honours If-Range', async () => {
    await upload(KEY, TEXT)
    const etag = (await get({}, 'HEAD')).headers.get('etag') ?? ''
    expect((await get({ Range: 'bytes=0-3', 'If-Range': etag })).status).toBe(206)
    expect((await get({ Range: 'bytes=0-3', 'If-Range': '"old"' })).status).toBe(200)
  })

  it('answers HEAD without a body', async () => {
    await upload(KEY, TEXT)
    const response = await get({ Range: 'bytes=0-3' }, 'HEAD')
    expect(response.status).toBe(200)
    expect(response.headers.get('content-length')).toBe('10')
    expect(await response.text()).toBe('')
  })

  it('knows the types of thumbnails and captions', async () => {
    await upload(KEY.replace('mp4', 'jpg'))
    await upload(KEY.replace('mp4', 'vtt'))
    expect((await call(`/media/${KEY.replace('mp4', 'jpg')}`)).headers.get('content-type')).toBe('image/jpeg')
    expect((await call(`/media/${KEY.replace('mp4', 'vtt')}`)).headers.get('content-type')).toBe('text/vtt; charset=utf-8')
  })

  it('never serves other files from the bucket', async () => {
    await addPapers(paper('2601.00001'))
    await json('/api/feed/candidates')
    for (const path of ['feeds/candidates.json', 'feeds%2Fcandidates.json', '..%2Ffeeds%2Fcandidates.json', 'candidates.json', `${KEY}.exe`, KEY.toUpperCase(), KEY]) {
      const { status, body } = await json(`/media/${path}`)
      expect(status, path).toBe(404)
      expect(body.error.code).toBe('not_found')
    }
    expect((await get({ Range: 'bytes=0-3' })).status).toBe(404)
  })

  it('reads ranges of very large files correctly', () => {
    expect(parseRange('bytes=4294967296-', 5e9)).toEqual({ offset: 4294967296, length: 5e9 - 4294967296 })
    expect(parseRange(undefined, 10)).toBe('all')
  })
})

describe('PUT /api/worker/media', () => {
  it('stores a file once and records its size', async () => {
    expect((await upload(KEY, TEXT)).status).toBe(201)
    const again = await upload(KEY, TEXT)
    expect(again).toMatchObject({ status: 200, body: { key: KEY, bytes: 10, url: `/media/${KEY}` } })
    expect(await env.DB.prepare('SELECT count(*) AS n, sum(bytes) AS bytes FROM media').first()).toEqual({ n: 1, bytes: 10 })
  })

  it('refuses bad names, empty files, missing lengths and files that are too large', async () => {
    for (const name of ['x.mp4', `${'a'.repeat(32)}.exe`, `${'A'.repeat(32)}.mp4`, `${'g'.repeat(32)}.mp4`, `..%2F${KEY}`]) expect((await upload(name)).status, name).toBe(400)
    expect((await json(`/api/worker/media/${KEY}`, { method: 'PUT', headers: { ...WORKER, 'Content-Length': '0' } })).status).toBe(400)
    const stream = new ReadableStream({ start: (s) => (s.enqueue(new TextEncoder().encode(TEXT)), s.close()) })
    expect((await json(`/api/worker/media/${KEY}`, { method: 'PUT', headers: WORKER, body: stream })).status).toBe(411)
    const big = await json(`/api/worker/media/${KEY}`, { method: 'PUT', headers: { ...WORKER, 'Content-Length': '96000000' }, body: TEXT })
    expect(big.status).toBe(413)
    expect((await upload(KEY.replace('mp4', 'vtt'), new Uint8Array(1_000_001))).status).toBe(413)
    expect((await env.DB.prepare('SELECT count(*) AS n FROM media').first())?.n).toBe(0)
  })
})

describe('the storage guard', () => {
  const setMax = (bytes: number) => ((env as { MAX_STORAGE_BYTES: string }).MAX_STORAGE_BYTES = String(bytes))
  const old = { published_at: hoursAgo(24 * 40) }
  const hex = (n: number) => `${'f'.repeat(30)}${String(n).padStart(2, '0')}.mp4`

  it('removes the least-watched old video but keeps its row, and the paper can be queued again', async () => {
    try {
      await addPapers(paper('2601.00001', { ...old, votes: 9 }), paper('2601.00002', { ...old, votes: 9 }), paper('2601.00003', { votes: 9 }))
      const watched = await publishVideo('2601.00001', {}, 1000)
      const ignored = await publishVideo('2601.00002', {}, 1000)
      const fresh = await publishVideo('2601.00003', {}, 1000)
      await env.DB.prepare(`UPDATE papers SET starts = 50 WHERE id = '2601.00001'`).run()
      setMax(3500)
      expect((await upload(hex(1), new Uint8Array(900))).status).toBe(201)

      const rows = await env.DB.prepare('SELECT id, status FROM videos').all<{ id: string; status: string }>()
      expect(Object.fromEntries(rows.results.map((r) => [r.id, r.status]))).toEqual({ [watched.id]: 'published', [ignored.id]: 'evicted', [fresh.id]: 'published' })
      expect((await call(`/media/${ignored.video_key}`)).status).toBe(404)
      expect((await call(`/media/${watched.video_key}`)).status).toBe(200)
      expect((await json('/api/papers/2601.00002')).body.video).toBeNull()
      expect((await json('/api/feed/videos')).body.items).toHaveLength(2)
    } finally {
      setMax(8e9)
    }
  })

  it('answers 507 and removes nothing when that cannot make enough room', async () => {
    try {
      await addPapers(paper('2601.00001', old), paper('2601.00002'))
      await publishVideo('2601.00001', {}, 1000)
      await publishVideo('2601.00002', {}, 1000)
      setMax(2100)
      const { status, body } = await upload(hex(1), new Uint8Array(1500))
      expect(status).toBe(507)
      expect(body.error.code).toBe('storage_full')
      expect((await json('/api/feed/videos')).body.items).toHaveLength(2)
      expect((await call(`/media/${hex(1)}`)).status).toBe(404)
    } finally {
      setMax(8e9)
    }
  })

  it('does not let two uploads at once take the same space', async () => {
    try {
      setMax(1000)
      const replies = await Promise.all([1, 2, 3, 4].map((n) => upload(hex(n), new Uint8Array(400))))
      expect(replies.map((r) => r.status).sort()).toEqual([201, 201, 507, 507])
    } finally {
      setMax(8e9)
    }
  })

  it('cleans up files of rejected videos and forgotten uploads after a day, keeping the rows', async () => {
    await addPapers(paper('2601.00001'), paper('2601.00002'))
    const rejected = await addVideo('2601.00001')
    const waiting = await addVideo('2601.00002')
    await post(`/api/admin/videos/${rejected.id}/reject`, { note: 'no' }, ADMIN)
    await upload(hex(5))
    await refreshNow()
    expect((await call(`/media/${rejected.video_key}`)).status).toBe(200)
    await env.DB.prepare('UPDATE media SET created_at = ?').bind(hoursAgo(25)).run()
    await refreshNow()
    expect((await call(`/media/${rejected.video_key}`)).status).toBe(404)
    expect((await call(`/media/${hex(5)}`)).status).toBe(404)
    expect((await call(`/media/${waiting.video_key}`)).status).toBe(200)
    expect((await env.DB.prepare('SELECT count(*) AS n FROM videos').first())?.n).toBe(2)
    expect((await env.DB.prepare('SELECT count(*) AS n FROM media').first())?.n).toBe(3)
  })
})
