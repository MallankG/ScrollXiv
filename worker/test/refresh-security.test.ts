import { createExecutionContext, createScheduledController, waitOnExecutionContext } from 'cloudflare:test'
import { env } from 'cloudflare:workers'
import { describe, expect, it } from 'vitest'
import { address } from '../src/auth.ts'
import worker, { app } from '../src/index.ts'
import { SECURITY_HEADERS } from '../src/pages.ts'
import { refresh } from '../src/refresh.ts'
import vercel from '../../web/vercel.json'
import { addPapers, ADMIN, call, countingEnv, dayAgo, DEVICE, hfPaper, hoursAgo, json, mockHuggingFace, paper, post, publishVideo, refreshNow, videoBody, WORKER, sameMinute } from './helpers.ts'

const A = '2601.00001'
const B = '2601.00002'
const row = (id: string) => env.DB.prepare('SELECT * FROM papers WHERE id = ?').bind(id).first<Record<string, number>>()
const count = async (table: string) => (await env.DB.prepare(`SELECT count(*) AS n FROM ${table}`).first<{ n: number }>())?.n

describe('refresh', () => {
  it('adds each event to the totals once', async () => {
    await addPapers(paper(A))
    const event = (kind: string) => ({ paper_id: A, kind })
    await post('/api/events', { device: DEVICE, events: [event('start'), event('start'), event('finish'), event('skip')] })
    await Promise.all([refresh(env), refresh(env)])
    expect(await row(A)).toMatchObject({ starts: 2, finishes: 1 })
    await post('/api/events', { device: DEVICE, events: [event('finish')] })
    await refreshNow()
    expect(await row(A)).toMatchObject({ starts: 2, finishes: 2 })
  })

  it('scores from reactions and lets old papers cool down, without needless writes', async () => {
    await addPapers(paper(A), paper(B, { votes: 100 }))
    await post(`/api/papers/${A}/react`, { device: DEVICE, kind: 'save', on: true })
    await refreshNow()
    expect((await row(A))?.hot).toBeCloseTo(Math.log(2) / 17 ** 0.8, 3)
    expect((await refreshNow()).body).toMatchObject({ ok: true, papers_updated: 0 })
    const before = (await row(B))?.hot ?? 0
    await env.DB.prepare('UPDATE papers SET published_at = ? WHERE id = ?').bind(hoursAgo(100), B).run()
    await refreshNow()
    expect((await row(B))?.hot).toBeLessThan(before / 2)
  })

  it('queues the most wanted papers without a video, requests first', async () => {
    await addPapers(
      ...Array.from({ length: 30 }, (_, i) => paper(`2602.${String(i).padStart(5, '0')}`, { votes: i + 1 })),
      paper(A, { votes: 999 }),
      paper(B, { published_at: hoursAgo(24 * 300), votes: 500 }),
    )
    await publishVideo(A)
    await post('/api/papers/2602.00000/react', { device: DEVICE, kind: 'request', on: true })
    expect((await refreshNow()).body.jobs_added).toBe(20)
    const { body } = await json('/api/admin/queue', { headers: ADMIN })
    const papers = body.items.map((j: { paper_id: string }) => j.paper_id)
    expect(papers.slice(0, 2)).toEqual(['2602.00000', '2602.00029'])
    expect(papers).not.toContain(A) // has a video
    expect(papers).not.toContain(B) // too old and nobody asked
    expect((await refreshNow()).body.jobs_added).toBe(0)
  })

  it('does not queue what failed this week or was rejected', async () => {
    await addPapers(paper(A, { votes: 5 }), paper(B, { votes: 5 }))
    const { body } = await post('/api/worker/videos', await videoBody(B), WORKER)
    await post(`/api/admin/videos/${body.id}/reject`, { note: 'no' }, ADMIN)
    await env.DB.prepare(`INSERT INTO jobs (id, kind, paper_id, status, created_at, updated_at) VALUES ('x', 'make_video', ?1, 'failed', ?2, ?2)`)
      .bind(A, hoursAgo(1))
      .run()
    expect((await refreshNow()).body.jobs_added).toBe(0)
    await env.DB.prepare('UPDATE jobs SET updated_at = ?').bind(hoursAgo(24 * 8)).run()
    expect((await refreshNow()).body.jobs_added).toBe(1)
  })

  it('drops automatic jobs nobody wants any more, but never those of an admin', async () => {
    await addPapers(...Array.from({ length: 50 }, (_, i) => paper(`2602.${String(i).padStart(5, '0')}`)))
    await env.DB.prepare(
      `INSERT INTO jobs (id, kind, paper_id, priority, created_at, updated_at) SELECT id, 'make_video', id, CAST(substr(id, 6) AS INTEGER) / 100.0, ?1, ?1 FROM papers`,
    ).bind(hoursAgo(1)).run()
    await post('/api/admin/queue', { paper_id: '2602.00000' }, ADMIN)
    await refreshNow()
    const left = (await env.DB.prepare('SELECT paper_id FROM jobs ORDER BY priority').all<{ paper_id: string }>()).results.map((j) => j.paper_id)
    expect(left).toHaveLength(41)
    expect(left).toContain('2602.00000')
    expect(left).not.toContain('2602.00001')
  })

  it('removes old rows and keeps the rest', async () => {
    await addPapers(paper(A), paper(B))
    const insert = 'INSERT INTO events (device, paper_id, kind, created_at) VALUES (?, ?, ?, ?)'
    await env.DB.batch([
      env.DB.prepare(insert).bind('d', A, 'start', hoursAgo(24 * 91)),
      env.DB.prepare(insert).bind('d', A, 'start', hoursAgo(24 * 89)),
      env.DB.prepare('INSERT INTO paper_stats VALUES (?, ?, 1, 1, 1)').bind(A, dayAgo(31)),
      env.DB.prepare('INSERT INTO search_cache VALUES (?, ?, ?)').bind('old', '[]', hoursAgo(1)),
      env.DB.prepare('INSERT INTO search_cache VALUES (?, ?, ?)').bind('new', '[]', hoursAgo(-1)),
    ])
    await refreshNow()
    expect(await count('events')).toBe(1)
    expect(await count('paper_stats')).toBe(2)
    expect(await count('search_cache')).toBe(1)
    expect((await row(A))?.starts).toBe(2) // both were counted before the old one went
    await env.DB.prepare('UPDATE events SET created_at = ?').bind(hoursAgo(24 * 100)).run()
    await refreshNow()
    expect(await count('events')).toBe(0)
    await post('/api/events', { device: DEVICE, events: [{ paper_id: A, kind: 'start' }] })
    await refreshNow()
    expect((await row(A))?.starts).toBe(3)
  })

  it('forgets year-old papers that nobody used', async () => {
    const old = { published_at: hoursAgo(24 * 500), similar: [[A, 0.9]] }
    await addPapers(paper(A, old), paper(B, old), paper('2601.00003', old), paper('2601.00004'))
    await publishVideo(B)
    await post('/api/papers/2601.00003/react', { device: DEVICE, kind: 'save', on: true })
    await env.DB.prepare('UPDATE papers SET added_at = ?').bind(hoursAgo(24 * 400)).run()
    await refreshNow()
    expect((await env.DB.prepare('SELECT id FROM papers ORDER BY id').all()).results).toEqual([{ id: B }, { id: '2601.00003' }, { id: '2601.00004' }])
    mockHuggingFace(() => [])
    expect((await json(`/api/search?q=${encodeURIComponent('abstract of')}`)).body.items).toHaveLength(3)
  })

  it('runs from the hourly timer', async () => {
    await addPapers(paper(A))
    await post(`/api/papers/${A}/react`, { device: DEVICE, kind: 'like', on: true })
    const ctx = createExecutionContext()
    await worker.scheduled(createScheduledController({ cron: '7 * * * *' }), env, ctx)
    await waitOnExecutionContext(ctx)
    expect((await row(A))?.hot).toBeGreaterThan(0)
  })

  it('works on an empty database', async () => {
    expect((await refreshNow()).status).toBe(200)
    for (const path of ['/api/feed/new', '/api/feed/new?tab=rising', '/api/feed/videos', '/api/feed/candidates']) expect((await json(path)).body.items).toEqual([])
    expect((await json('/api/health')).body).toEqual({ ok: true, papers: 0, videos: 0 })
  })
})

describe('the limit of 50 database queries per request', () => {
  it('is respected by the heaviest routes', async () => {
    await addPapers(...Array.from({ length: 48 }, (_, i) => paper(`2602.${String(i).padStart(5, '0')}`, { votes: i })), paper(A, { published_at: hoursAgo(24 * 60) }), paper('2401.00001', { published_at: hoursAgo(24 * 700) }))
    await publishVideo(A)
    await env.DB.prepare('UPDATE papers SET added_at = ? WHERE id = ?').bind(hoursAgo(24 * 400), '2401.00001').run()
    mockHuggingFace(() => Array.from({ length: 20 }, (_, i) => ({ paper: hfPaper(`2503.${String(i).padStart(5, '0')}`) })))
    const file = new Uint8Array(100)
    const requests: [string, RequestInit][] = [
      ['/api/worker/refresh', { method: 'POST', headers: WORKER }],
      ['/api/worker/papers', { method: 'POST', headers: WORKER, body: JSON.stringify({ papers: [paper(B, { similar: [[A, 0.9]] })] }) }],
      [`/api/worker/media/${'e'.repeat(32)}.mp4`, { method: 'PUT', headers: { ...WORKER, 'Content-Length': '100' }, body: file }],
      ['/api/search?q=robot', {}],
      ['/api/feed/new', {}],
      ['/api/feed/candidates', {}],
      [`/api/papers/${A}`, {}],
    ]
    for (const [path, init] of requests) {
      const counting = countingEnv()
      const used = (await env.DB.prepare('SELECT coalesce(sum(bytes), 0) AS n FROM media').first<{ n: number }>())?.n ?? 0
      counting.env.MAX_STORAGE_BYTES = String(used + 95) // makes the upload remove a video first
      const response = await app.fetch(new Request(`https://scrollxiv.test${path}`, init), counting.env, createExecutionContext())
      await response.arrayBuffer()
      expect(response.status, path).toBeLessThan(300)
      expect(counting.count(), path).toBeLessThan(25)
    }
    expect(await row('2401.00001')).toBeNull() // so the refresh above really did its rarest work
    expect((await env.DB.prepare(`SELECT status FROM videos`).first())?.status).toBe('evicted') // and so did the upload
  })
})

describe('tokens', () => {
  const adminRoutes: [string, string][] = [
    ['GET', '/api/admin/review'], ['POST', '/api/admin/videos/x/approve'], ['POST', '/api/admin/videos/x/reject'], ['POST', '/api/admin/videos/x/scenes/s1/redo'],
    ['GET', '/api/admin/queue'], ['POST', '/api/admin/queue'], ['GET', '/api/admin/reports'], ['POST', '/api/admin/reports/1/resolve'],
  ]
  const workerRoutes: [string, string][] = [
    ['POST', '/api/worker/papers'], ['POST', '/api/worker/refresh'], ['POST', '/api/worker/jobs/claim'], ['POST', '/api/worker/jobs/x/heartbeat'],
    ['POST', '/api/worker/jobs/x/fail'], ['PUT', `/api/worker/media/${'a'.repeat(32)}.mp4`], ['POST', '/api/worker/videos'],
  ]
  it.each([...adminRoutes.map((r) => [...r, WORKER] as const), ...workerRoutes.map((r) => [...r, ADMIN] as const)])('%s %s needs its own token', async (method, path, otherToken) => {
    const right = (otherToken === WORKER ? ADMIN : WORKER).Authorization
    for (const Authorization of [undefined, '', 'Bearer', 'Bearer ', 'Bearer wrong', otherToken.Authorization, right.replace('Bearer', 'Basic'), `${right}x`, right.slice(0, -1)]) {
      const { status, body } = await json(path, { method, headers: Authorization === undefined ? {} : { Authorization }, body: method === 'GET' ? undefined : '{}' })
      expect(status).toBe(401)
      expect(body.error.code).toBe('unauthorized')
    }
  })

  it('stay closed when the secret was never set', async () => {
    for (const ADMIN_TOKEN of ['', undefined as unknown as string]) {
      for (const Authorization of ['Bearer ', 'Bearer undefined', 'Bearer']) {
        const request = new Request('https://scrollxiv.test/api/admin/review', { headers: { Authorization } })
        expect((await app.fetch(request, { ...env, ADMIN_TOKEN }, createExecutionContext())).status).toBe(401)
      }
    }
  })

  it('cannot be guessed without end', { timeout: 45_000 }, async () => {
    await sameMinute()
    const headers = { Authorization: 'Bearer guess', 'cf-connecting-ip': '203.0.113.50' }
    const codes = []
    for (let i = 0; i < 25; i++) codes.push((await call('/api/admin/review', { headers })).status)
    expect(codes[0]).toBe(401)
    expect(codes.at(-1)).toBe(429)
  })

  it('keep private answers out of caches', async () => {
    expect((await call('/api/admin/queue', { headers: ADMIN })).headers.get('cache-control')).toBe('no-store')
  })
})

describe('pages', () => {
  it('share pages carry the title and preview image of the paper', async () => {
    await addPapers(paper(A, { title: 'Attention Is All You Need' }))
    const video = await publishVideo(A)
    const response = await call(`/abs/${A}v2`)
    const html = await response.text()
    expect(response.headers.get('content-type')).toContain('text/html')
    expect(html).toContain('<title>Attention Is All You Need | ScrollXiv</title>')
    expect(html).toContain(`<meta property="og:image" content="https://scrollxiv.test/media/${video.thumbnail_key}">`)
    expect(html).toContain(`<link rel="canonical" href="https://scrollxiv.test/abs/${A}">`)
    expect(html).toContain('<div id="root">')
    expect(html).not.toContain('Default')
    expect(html.match(/og:title/g)).toHaveLength(1)
  })

  it('share pages use the public address when another site shows them', async () => {
    await addPapers(paper(A))
    const request = new Request(`https://api.example/abs/${A}`)
    const html = await (await app.fetch(request, { ...env, PUBLIC_URL: 'https://app.example' })).text()
    expect(html).toContain(`<link rel="canonical" href="https://app.example/abs/${A}">`)
    expect(html).not.toContain('api.example')
  })

  it('the Vercel copy sends the same security headers', async () => {
    const [everyPage] = vercel.headers
    const sent = Object.fromEntries(everyPage!.headers.map(({ key, value }) => [key, value]))
    const { headers } = await call('/')
    for (const [key, value] of Object.entries(sent)) expect(headers.get(key), key).toBe(value)
    for (const key of [...Object.keys(SECURITY_HEADERS), 'Content-Security-Policy']) expect(sent).toHaveProperty(key)
  })

  it('escape everything that comes from a paper', async () => {
    const evil = `"><script>alert(1)</script><img src=x onerror='alert(2)'> & </title>`
    await addPapers(paper(A, { title: evil, summary: evil }))
    const html = await (await call(`/abs/${A}`)).text()
    expect(html).not.toContain('<script>')
    expect(html).not.toContain('<img')
    expect(html).toContain('&lt;script')
    expect(html.match(/<\/title>/g)).toHaveLength(1)
    let title = ''
    let shared = ''
    await new HTMLRewriter()
      .on('meta[property="og:title"]', { element: (e) => void (title = e.getAttribute('content') ?? '') })
      .on('meta', { element: (e) => void (shared += e.getAttribute('onerror') ?? '') })
      .transform(new Response(html))
      .text()
    expect(title.replaceAll('&quot;', '"').replaceAll('&lt;', '<').replaceAll('&gt;', '>').replaceAll('&#39;', "'").replaceAll('&amp;', '&')).toBe(evil)
    expect(shared).toBe('')
  })

  it('show the normal app for unknown or strange ids, without asking Hugging Face', async () => {
    for (const path of ['/abs/2601.55555', '/abs/nonsense', '/abs/%3Cscript%3E', '/abs/a/b/c']) {
      const response = await call(path)
      expect(response.status, path).toBe(200)
      const html = await response.text()
      expect(html).toContain('Default title')
      expect(html).not.toContain('<script>')
    }
  })

  it('serve the app for every address, with a strict policy', async () => {
    for (const path of ['/', '/index.html', '/saved', '/search?q=x', `/abs/${A}`]) {
      const response = await call(path, { redirect: 'manual' })
      expect(response.status, path).toBe(200)
      expect(await response.text()).toContain('<div id="root">')
      const policy = response.headers.get('content-security-policy') ?? ''
      expect(policy).toContain(`script-src 'self';`)
      expect(policy).toContain(`frame-ancestors 'none'`)
      expect(response.headers.get('x-content-type-options')).toBe('nosniff')
      expect(response.headers.get('x-frame-options')).toBe('DENY')
    }
    expect(await (await call('/sw.js')).text()).toContain('self.x')
  })
})

describe('the api in general', () => {
  it('lists topics', async () => {
    const { body } = await json('/api/topics')
    expect(body.items).toHaveLength(14)
    expect(body.items[0]).toEqual({ id: 'language-models', label: 'Language models' })
  })

  it('answers unknown addresses and errors as JSON, with security headers and no details', async () => {
    for (const [path, init] of [['/api/nope', {}], ['/api/papers', { method: 'DELETE' }], ['/media/', {}], ['/api/worker/nope', { method: 'POST', headers: WORKER }]] as const) {
      const { status, body, headers } = await json(path, init)
      expect(status, path).toBe(404)
      expect(body.error.code).toBe('not_found')
      expect(headers.get('content-security-policy')).toContain(`default-src 'none'`)
    }
    const failing = (message: string) => ({ ...env, DB: { prepare: () => { throw new Error(message) } } as unknown as D1Database })
    const ask = (message: string) => app.fetch(new Request('https://scrollxiv.test/api/health'), failing(message), createExecutionContext())
    const broken = await ask('secret table detail')
    expect(broken.status).toBe(500)
    expect(await broken.text()).not.toContain('secret table detail')
    expect((await ask('D1_ERROR: daily row write limit exceeded')).status).toBe(503)
  })

  it('counts a whole IPv6 network as one address', () => {
    const from = (ip?: string) => address({ req: { header: () => ip } } as unknown as Parameters<typeof address>[0])
    expect(from('2001:db8:1:2:3:4:5:6')).toBe(from('2001:db8:1:2:ffff::1'))
    expect(from('2001:db8::1')).toBe('2001:db8:0:0')
    expect(from('2001:db8:1:2::')).not.toBe(from('2001:db8:1:3::'))
    expect(from('::1')).toBe('0:0:0:0')
    expect(from('203.0.113.1')).toBe('203.0.113.1')
    expect(from()).toBe('local')
  })
})
