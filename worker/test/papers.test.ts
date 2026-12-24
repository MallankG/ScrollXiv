import { env } from 'cloudflare:workers'
import { describe, expect, it } from 'vitest'
import { check } from '../src/http.ts'
import { paperIn, savePapers } from '../src/papers.ts'
import { addPapers, ADMIN, call, dayAgo, DEVICE, hfPaper, hoursAgo, json, mockHuggingFace, paper, post, publishVideo, WORKER, sameMinute } from './helpers.ts'

const A = '2601.00001'
const B = '2601.00002'

const column = async (id: string, name: string) =>
  (await env.DB.prepare(`SELECT ${name} AS v FROM papers WHERE id = ?`).bind(id).first<{ v: unknown }>())?.v

describe('saving papers', () => {
  it('stores a paper and returns it in the agreed shape', async () => {
    await addPapers(paper(A, { votes: 3, stars: 10, comments: 1, code_url: 'https://github.com/a/b', license: 'CC BY 4.0', version: 2 }))
    const { status, body } = await json(`/api/papers/${A}`)
    expect(status).toBe(200)
    expect(body).toEqual({
      id: A,
      title: `Paper ${A}`,
      authors: ['Ada Lovelace', 'Alan Turing'],
      summary: `Summary of ${A}.`,
      topics: ['vision'],
      code_url: 'https://github.com/a/b',
      published_at: expect.stringMatching(/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/),
      featured_at: null,
      votes: 3,
      comments: 1,
      stars: 10,
      stars_gained: 0,
      likes: 0,
      saves: 0,
      requests: 0,
      hot: expect.any(Number),
      reason: '3 votes, 10 GitHub stars',
      video: null,
      abstract: `Abstract of ${A}.`,
      license: 'CC BY 4.0',
      arxiv_url: `https://arxiv.org/abs/${A}`,
      timeline: [],
      similar: [],
    })
    // (ln(4) + 0.5*ln(2)) / (5+12)^0.8
    expect(body.hot).toBeCloseTo((Math.log(4) + 0.5 * Math.log(2)) / 17 ** 0.8, 3)
  })

  it('never erases a field that is null or left out, and updates the ones that are sent', async () => {
    const embedding = 'A'.repeat(512)
    await addPapers(paper(A, { votes: 9, stars: 50, embedding, license: 'MIT', code_url: 'https://x.org/' }))
    await addPapers({ id: A, title: 'New title', authors: ['Someone'], abstract: 'New abstract', published_at: hoursAgo(5), summary: null, votes: null, embedding: null })
    const { body } = await json(`/api/papers/${A}`)
    expect(body).toMatchObject({ title: 'New title', authors: ['Someone'], abstract: 'New abstract', votes: 9, stars: 50, license: 'MIT', code_url: 'https://x.org/', summary: `Summary of ${A}.`, topics: ['vision'] })
    expect(await column(A, 'embedding')).toBe(embedding)
    await addPapers(paper(A, { votes: 0 }))
    expect(await column(A, 'votes')).toBe(0)
  })

  it('writes nothing when a full batch is sent again unchanged', async () => {
    const batch = Array.from({ length: 50 }, (_, i) =>
      check(paperIn, paper(`2601.${String(i).padStart(5, '0')}`, {
        votes: i, stars: i, featured_at: hoursAgo(2), embedding: 'B'.repeat(512),
        similar: Array.from({ length: 20 }, (_, j) => [`2601.${String((i + j + 1) % 50).padStart(5, '0')}`, 0.8 + j / 100]),
      })),
    )
    const written = async () => {
      let rows = 0
      const db = new Proxy(env.DB, {
        get: (target, name) =>
          name === 'batch'
            ? async (statements: D1PreparedStatement[]) => {
                const results = await target.batch(statements)
                rows += results.reduce((sum, r) => sum + r.meta.rows_written, 0)
                return results
              }
            : Reflect.get(target, name).bind(target),
      })
      await savePapers(db, batch)
      return rows
    }
    expect(await written()).toBeGreaterThan(1000)
    expect(await written()).toBe(0)
    batch[3]!.votes = 77
    batch[3]!.similar![0]![1] = 0.91
    const few = await written()
    expect(few).toBeGreaterThan(1)
    expect(few).toBeLessThan(15)
  })

  it('removes the version from ids and keeps the last of duplicates in a batch', async () => {
    await addPapers(paper(`${A}v3`, { title: 'First' }), paper(A, { title: 'Second' }))
    expect((await json(`/api/papers/${A}v1`)).body.title).toBe('Second')
    expect((await json('/api/health')).body.papers).toBe(1)
  })

  it('keeps the date Hugging Face featured a paper, and counts its age from the later date', async () => {
    const featured_at = hoursAgo(3)
    await addPapers(paper(A, { votes: 10, published_at: hoursAgo(200), featured_at }))
    const { body } = await json(`/api/papers/${A}`)
    expect(body.featured_at).toBe(featured_at)
    expect(body.hot).toBeCloseTo(Math.log(11) / 15 ** 0.8, 3)
    await addPapers(paper(A, { votes: 10, published_at: hoursAgo(200), featured_at: null }))
    expect((await json(`/api/papers/${A}`)).body.featured_at).toBe(featured_at)
    await addPapers(paper(B, { votes: 10, published_at: hoursAgo(3), featured_at: hoursAgo(200) }))
    expect((await json(`/api/papers/${B}`)).body.hot).toBeCloseTo(body.hot, 3)
  })

  it('guesses topics by keyword when none are sent', async () => {
    await addPapers(paper(A, { topics: undefined, title: 'A humanoid robot that walks', abstract: 'Robot locomotion with reinforcement learning.' }))
    expect((await json(`/api/papers/${A}`)).body.topics[0]).toBe('robotics')
  })

  it('keeps similar papers in order and replaces them', async () => {
    const C = '2601.00003'
    await addPapers(paper(B), paper(C), paper('2601.00004'), paper(A, { similar: [[B, 0.8], [C, 0.9], ['2601.99999', 0.95], [A, 1], ['2601.00004', 0.79]] }))
    expect((await json(`/api/papers/${A}`)).body.similar.map((p: { id: string }) => p.id)).toEqual([C, B])
    await addPapers(paper(A, { similar: [[B, 0.85]] }))
    expect((await json(`/api/papers/${A}`)).body.similar.map((p: { id: string }) => p.id)).toEqual([B])
    await addPapers(paper(A)) // left out, so nothing changes
    expect((await json(`/api/papers/${A}`)).body.similar).toHaveLength(1)
    await addPapers(paper(A, { similar: [[B, 0.7]] })) // no longer close enough
    expect((await json(`/api/papers/${A}`)).body.similar).toEqual([])
  })

  it('counts stars gained over the week, but not the first known count', async () => {
    await addPapers(paper(A, { stars: 5000 }))
    expect(await column(A, 'stars_gained')).toBe(0)
    await env.DB.prepare('INSERT INTO paper_stats VALUES (?, ?, 0, 0, 4000), (?, ?, 0, 0, 0), (?, ?, 0, 0, 10)')
      .bind(A, dayAgo(3), A, dayAgo(5), A, dayAgo(12))
      .run()
    await addPapers(paper(A, { stars: 4900 }))
    expect(await column(A, 'stars_gained')).toBe(900)
    expect((await json(`/api/papers/${A}`)).body.reason).toBe('900 new stars this week')
  })

  it('shortens long author lists in feeds but not on the paper page', async () => {
    await addPapers(paper(A, { authors: Array.from({ length: 40 }, (_, i) => `Author ${i}`) }))
    expect((await json(`/api/papers?ids=${A}`)).body.items[0].authors).toHaveLength(10)
    expect((await json(`/api/papers/${A}`)).body.authors).toHaveLength(40)
  })

  it.each([
    ['a bad id', { id: '../etc/passwd' }],
    ['no title', { title: ' ' }],
    ['a script link', { code_url: 'javascript:alert(1)' }],
    ['an unknown topic', { topics: ['cooking'] }],
    ['negative votes', { votes: -1 }],
    ['a bad date', { published_at: 'yesterday' }],
    ['a short embedding', { embedding: 'AAAA' }],
    ['a very long abstract', { abstract: 'x'.repeat(20_001) }],
    ['authors as text', { authors: 'Ada' }],
  ])('refuses %s', async (_name, change) => {
    const { status, body } = await post('/api/worker/papers', { papers: [paper(A), paper(B, change)] }, WORKER)
    expect(status).toBe(400)
    expect(body.error.code).toBe('bad_request')
    expect(body.error.message).toContain('papers.1')
    expect((await json('/api/health')).body.papers).toBe(0)
  })

  it('refuses more than 50 papers, an empty list, bad JSON and huge bodies', async () => {
    const many = Array.from({ length: 51 }, (_, i) => paper(`2601.${String(i).padStart(5, '0')}`))
    expect((await post('/api/worker/papers', { papers: many }, WORKER)).status).toBe(400)
    expect((await post('/api/worker/papers', { papers: [] }, WORKER)).status).toBe(400)
    expect((await post('/api/worker/papers', '{"papers":', WORKER)).body.error.code).toBe('bad_json')
    expect((await post('/api/worker/papers', 'x'.repeat(1_600_000), WORKER)).status).toBe(413)
  })

  it('accepts a full batch of 50 large papers', async () => {
    const many = Array.from({ length: 50 }, (_, i) =>
      paper(`2601.${String(i).padStart(5, '0')}`, {
        abstract: 'word '.repeat(600),
        embedding: 'B'.repeat(512),
        similar: Array.from({ length: 20 }, (_, j) => [`2601.${String((i + j + 1) % 50).padStart(5, '0')}`, 0.8 + j / 100]),
      }),
    )
    await addPapers(...many)
    expect((await json('/api/health')).body.papers).toBe(50)
    expect((await json('/api/papers/2601.00007')).body.similar).toHaveLength(12)
  })

  it('stores text as data, never as SQL', async () => {
    const title = `Robert'); DROP TABLE papers;-- "x" $.id`
    await addPapers(paper(A, { title }))
    expect((await json(`/api/papers/${A}`)).body.title).toBe(title)
  })
})

describe('reading papers', () => {
  it('returns several papers in the asked order and skips unknown ones', async () => {
    await addPapers(paper(A), paper(B))
    const { body } = await json(`/api/papers?ids=${B},2601.55555,${A},${B}`)
    expect(body.items.map((p: { id: string }) => p.id)).toEqual([B, A])
    expect(body.next_cursor).toBeNull()
    expect((await json('/api/papers?ids=')).body.items).toEqual([])
  })

  it('refuses more than 50 ids, bad ids and a missing parameter', async () => {
    expect((await json(`/api/papers?ids=${Array(51).fill(A).join(',')}`)).status).toBe(400)
    expect((await json(`/api/papers?ids=${A},'OR 1=1`)).status).toBe(400)
    expect((await json('/api/papers')).status).toBe(400)
  })

  it('handles old ids with a slash, encoded or not', async () => {
    await addPapers(paper('hep-th/9901001'))
    for (const path of ['/api/papers/hep-th/9901001', '/api/papers/hep-th%2F9901001', '/api/papers/hep-th/9901001v2']) {
      expect((await json(path)).body.id).toBe('hep-th/9901001')
    }
    const reaction = await post('/api/papers/hep-th/9901001/react', { device: DEVICE, kind: 'like', on: true })
    expect(reaction.body.likes).toBe(1)
  })

  it('includes the timeline of the published video, with sources cut to 300 characters', async () => {
    await addPapers(paper(A))
    await publishVideo(A)
    const { body } = await json(`/api/papers/${A}`)
    expect(body.video.url).toMatch(/^\/media\/[0-9a-f]{32}\.mp4$/)
    expect(body.timeline[0]).toMatchObject({ beat: 's1.b1', say: 'Hello.' })
    expect(body.timeline[0].sources[0].text).toHaveLength(300)
    expect(JSON.stringify(body)).not.toContain('storyboard')
  })

  it('refuses an id that is not from arXiv without asking anyone', async () => {
    for (const id of ['abc', '1234', '%3Cscript%3E', '2601.00001%27']) {
      expect((await json(`/api/papers/${id}`)).body.error.code).toBe('bad_id')
    }
  })
})

describe('papers we do not have', () => {
  it('are fetched from Hugging Face once and added', async () => {
    const outside = mockHuggingFace((url) => {
      expect(url.href).toBe(`https://huggingface.co/api/papers/${A}`)
      return hfPaper(A, { submittedOnDailyAt: '2026-01-05T00:00:00.000Z' })
    })
    const { status, body } = await json(`/api/papers/${A}`)
    expect(status).toBe(200)
    expect(body).toMatchObject({ title: `Hugging Face ${A}`, votes: 7, stars: 42, stars_gained: 0, authors: ['Grace Hopper'], code_url: 'https://github.com/example/robot', summary: 'A robot learns to walk. It uses reinforcement learning.' })
    expect(body.topics).toContain('robotics')
    expect(body.featured_at).toBe('2026-01-05T00:00:00Z')
    await json(`/api/papers/${A}`)
    expect(outside).toHaveBeenCalledTimes(1)
  })

  it('stay missing for a day when Hugging Face does not know them', async () => {
    const outside = mockHuggingFace(() => new Response('{}', { status: 404 }))
    expect((await json(`/api/papers/${A}`)).status).toBe(404)
    expect((await json(`/api/papers/${A}`)).body.error.code).toBe('not_found')
    expect(outside).toHaveBeenCalledTimes(1)
    await env.DB.prepare(`UPDATE search_cache SET expires_at = ?`).bind(hoursAgo(1)).run()
    await json(`/api/papers/${A}`)
    expect(outside).toHaveBeenCalledTimes(2)
  })

  it.each([
    ['is down', () => new Response('oops', { status: 500 })],
    ['refuses us', () => new Response('slow down', { status: 429 })],
    ['cannot be reached', () => Promise.reject(new Error('network'))],
    ['sends broken JSON', () => new Response('<html>')],
  ])('give a clear error when Hugging Face %s, and it is not remembered', async (_name, reply) => {
    mockHuggingFace(reply)
    const failed = await json(`/api/papers/${A}`)
    expect(failed.status).toBe(503)
    expect(failed.body.error.code).toBe('lookup_failed')
    mockHuggingFace(() => hfPaper(A))
    expect((await json(`/api/papers/${A}`)).status).toBe(200)
  })

  it('are not added when the answer is about another paper or is unusable', async () => {
    mockHuggingFace(() => hfPaper(B))
    expect((await json(`/api/papers/${A}`)).status).toBe(404)
    mockHuggingFace(() => ({ id: '2601.00009', title: '' }))
    expect((await json('/api/papers/2601.00009')).status).toBe(404)
    expect((await json('/api/health')).body.papers).toBe(0)
  })

  it('drop a dangerous code link from Hugging Face', async () => {
    mockHuggingFace(() => hfPaper(A, { githubRepo: 'javascript:alert(1)' }))
    expect((await json(`/api/papers/${A}`)).body.code_url).toBeNull()
  })

  it('cannot be used to flood Hugging Face from one address', { timeout: 15_000 }, async () => {
    await sameMinute()
    const outside = mockHuggingFace(() => new Response('{}', { status: 404 }))
    const headers = { 'cf-connecting-ip': '203.0.113.9' }
    const codes = []
    for (let i = 0; i < 25; i++) codes.push((await call(`/api/papers/2602.${String(i).padStart(5, '0')}`, { headers })).status)
    expect(codes.at(-1)).toBe(429)
    expect(outside.mock.calls.length).toBeLessThanOrEqual(20)
  })
})

describe('reactions', () => {
  const react = (body: unknown, id = A, headers = {}) => post(`/api/papers/${id}/react`, body, headers)

  it('count once per device and can be taken back', async () => {
    await addPapers(paper(A))
    const like = { device: DEVICE, kind: 'like', on: true }
    expect((await react(like)).body).toEqual({ likes: 1, saves: 0, requests: 0 })
    expect((await react(like)).body.likes).toBe(1)
    expect((await react({ ...like, device: DEVICE.toUpperCase() })).body.likes).toBe(1)
    expect((await react({ ...like, device: crypto.randomUUID() })).body.likes).toBe(2)
    expect((await react({ ...like, kind: 'save' })).body).toEqual({ likes: 2, saves: 1, requests: 0 })
    expect((await react({ ...like, kind: 'request' })).body.requests).toBe(1)
    expect((await react({ ...like, on: false })).body.likes).toBe(1)
    expect((await react({ ...like, on: false })).body.likes).toBe(1)
  })

  it('stay correct when the same tap arrives many times at once', async () => {
    await addPapers(paper(A))
    await Promise.all(Array.from({ length: 12 }, () => react({ device: DEVICE, kind: 'like', on: true })))
    expect(await column(A, 'likes')).toBe(1)
  })

  it('store only a salted hash of the device', async () => {
    await addPapers(paper(A))
    await react({ device: DEVICE, kind: 'like', on: true })
    await post('/api/events', { device: DEVICE, events: [{ paper_id: A, kind: 'start' }] })
    const stored = await env.DB.prepare('SELECT device FROM reactions UNION SELECT device FROM events').all<{ device: string }>()
    expect(stored.results).toHaveLength(1)
    expect(stored.results[0]?.device).toMatch(/^[0-9a-f]{32}$/)
    const plain = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(DEVICE))
    const unsalted = [...new Uint8Array(plain)].map((b) => b.toString(16).padStart(2, '0')).join('')
    expect(unsalted).not.toContain(stored.results[0]?.device)
  })

  it('refuse bad input and unknown papers', async () => {
    await addPapers(paper(A))
    for (const body of [{}, { device: 'me', kind: 'like', on: true }, { device: DEVICE, kind: 'likes = 99', on: true }, { device: DEVICE, kind: 'like', on: 'yes' }]) {
      expect((await react(body)).status).toBe(400)
    }
    expect((await react({ device: DEVICE, kind: 'like', on: true }, '2601.77777')).status).toBe(404)
    expect((await env.DB.prepare('SELECT count(*) AS n FROM reactions').first())?.n).toBe(0)
    expect((await react('x'.repeat(5000))).status).toBe(413)
  })

  it('are limited per device and per address', { timeout: 15_000 }, async () => {
    await sameMinute()
    await addPapers(paper(A))
    let last = 0
    for (let i = 0; i < 45; i++) last = (await react({ device: DEVICE, kind: 'like', on: i % 2 === 0 })).status
    expect(last).toBe(429)
    const headers = { 'cf-connecting-ip': '198.51.100.7' }
    const codes = await Promise.all(Array.from({ length: 160 }, () => react({ device: crypto.randomUUID(), kind: 'like', on: true }, A, headers)))
    expect(codes.some((r) => r.status === 429)).toBe(true)
    const refused = codes.find((r) => r.status === 429)
    expect(refused?.headers.get('retry-after')).toBe('60')
    expect(await column(A, 'likes')).toBeLessThanOrEqual(151)
  })
})

describe('events', () => {
  it('are stored in one go and leave out unknown papers', async () => {
    await addPapers(paper(A))
    const { status, body } = await post('/api/events', {
      device: DEVICE,
      events: [{ paper_id: A, kind: 'start' }, { paper_id: A, kind: 'finish', seconds: 88.5 }, { paper_id: '2601.77777', kind: 'start' }],
    })
    expect(status).toBe(202)
    expect(body).toEqual({ saved: 2 })
    const { results } = await env.DB.prepare('SELECT kind, seconds FROM events ORDER BY id').all()
    expect(results).toEqual([{ kind: 'start', seconds: null }, { kind: 'finish', seconds: 88.5 }])
  })

  it('refuse too many, unknown kinds, bad devices and huge bodies', async () => {
    await addPapers(paper(A))
    const event = { paper_id: A, kind: 'start' }
    expect((await post('/api/events', { device: DEVICE, events: Array(51).fill(event) })).status).toBe(400)
    expect((await post('/api/events', { device: DEVICE, events: Array(50).fill(event) })).body.saved).toBe(50)
    expect((await post('/api/events', { device: DEVICE, events: [] })).status).toBe(400)
    expect((await post('/api/events', { device: DEVICE, events: [{ ...event, kind: 'hack' }] })).status).toBe(400)
    expect((await post('/api/events', { device: DEVICE, events: [{ ...event, seconds: -1 }] })).status).toBe(400)
    expect((await post('/api/events', { device: '1', events: [event] })).status).toBe(400)
    expect((await post('/api/events', 'x'.repeat(30_000))).status).toBe(413)
  })
})

describe('reports', () => {
  it('are saved, listed for the admin and resolved', async () => {
    await addPapers(paper(A))
    const details = '<img src=x onerror=alert(1)>'
    expect((await post(`/api/papers/${A}/report`, { reason: 'copyright', details })).status).toBe(201)
    const { body } = await json('/api/admin/reports', { headers: ADMIN })
    expect(body.items[0]).toMatchObject({ paper_id: A, paper_title: `Paper ${A}`, reason: 'copyright', details, resolved_at: null })
    const resolved = await post(`/api/admin/reports/${body.items[0].id}/resolve`, {}, ADMIN)
    expect(resolved.body.resolved_at).toBeTruthy()
    expect((await post('/api/admin/reports/999/resolve', {}, ADMIN)).status).toBe(404)
  })

  it('refuse unknown papers, unknown reasons and long text', async () => {
    await addPapers(paper(A))
    expect((await post('/api/papers/2601.77777/report', { reason: 'wrong' })).status).toBe(404)
    expect((await post(`/api/papers/${A}/report`, { reason: 'spam' })).status).toBe(400)
    expect((await post(`/api/papers/${A}/report`, { reason: 'wrong', details: 'x'.repeat(2001) })).status).toBe(400)
  })

  it('stop at 50 open ones per paper and are limited per address', { timeout: 15_000 }, async () => {
    await sameMinute()
    await addPapers(paper(A))
    for (let i = 0; i < 55; i++) await post(`/api/papers/${A}/report`, { reason: 'wrong' })
    expect((await env.DB.prepare('SELECT count(*) AS n FROM reports').first())?.n).toBe(50)
    const headers = { 'cf-connecting-ip': '198.51.100.8' }
    const codes = []
    for (let i = 0; i < 25; i++) codes.push((await post(`/api/papers/${A}/report`, { reason: 'wrong' }, headers)).status)
    expect(codes.at(-1)).toBe(429)
  })
})
