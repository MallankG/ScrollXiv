import { env } from 'cloudflare:workers'
import { describe, expect, it } from 'vitest'
import { matchQuery } from '../src/search.ts'
import { idFromQuery } from '../src/ids.ts'
import { addPapers, hfPaper, hoursAgo, json, mockHuggingFace, paper, publishVideo, sameMinute } from './helpers.ts'

const ids = (body: { items: { id: string }[] }) => body.items.map((p) => p.id)
const find = (query: string) => json(`/api/search?${query}`)
const q = (text: string) => `q=${encodeURIComponent(text)}`

/** Enough papers that the search never needs Hugging Face. */
const manyAbout = (word: string, count = 6, extra = {}) =>
  Array.from({ length: count }, (_, i) => paper(`2602.${String(i).padStart(5, '0')}`, { title: `${word} number ${i}`, ...extra }))

describe('search in our index', () => {
  it('ranks a match in the title above one in the abstract', async () => {
    await addPapers(
      paper('2601.00001', { title: 'Something else', abstract: 'We study diffusion and diffusion and more diffusion.' }),
      paper('2601.00002', { title: 'Diffusion models', abstract: 'A study.' }),
      paper('2601.00003', { title: 'Unrelated', abstract: 'Nothing here.' }),
    )
    const { body } = await find(q('diffusion'))
    expect(ids(body)).toEqual(['2601.00002', '2601.00001'])
    expect(body.source).toBe('index')
  })

  it('finds authors, word forms and unfinished last words', async () => {
    await addPapers(paper('2601.00001', { title: 'Learning to walk', authors: ['Yoshua Bengio'] }))
    for (const text of ['bengio', 'walking', 'learn wal', 'what is learning']) expect(ids((await find(q(text))).body)).toEqual(['2601.00001'])
    expect(ids((await find(q('walk swim'))).body)).toEqual([])
  })

  it.each([
    `"`, `"unbalanced`, `a AND`, `NOT`, `OR OR`, `*`, `title:`, `title : robot`, `(((`, `robot*`, `^robot`, `-robot`, `NEAR(a b, 2)`, `robot" OR "1`,
    `'; DROP TABLE papers; --`, `{title}: x`, `%`, `\\`, `🤖`, `机器人`, `\u0000robot`, 'a'.repeat(300), 'x '.repeat(150),
  ])('never breaks on %j', async (text) => {
    await addPapers(paper('2601.00001', { title: 'A robot' }))
    const { status, body } = await find(q(text))
    expect(status).toBe(200)
    expect(Array.isArray(body.items)).toBe(true)
    expect((await json(`/api/suggest?${q(text)}`)).status).toBe(200)
    expect((await json('/api/health')).body.papers).toBe(1)
  })

  it('quotes every word', () => {
    expect(matchQuery('Robot OR "x" NEAR')).toBe('"robot" "x" "near"*')
    expect(matchQuery('the of')).toBe('"the" "of"*')
    expect(matchQuery('?!')).toBeNull()
  })

  it('filters by topic, code, date and video', async () => {
    await addPapers(
      ...manyAbout('robot'),
      paper('2601.00001', { title: 'robot arm', topics: ['robotics', 'vision'], code_url: 'https://github.com/a/b', published_at: '2025-03-01T00:00:00Z' }),
    )
    await publishVideo('2601.00001')
    for (const filter of ['topic=robotics', 'has_code=1', 'has_video=1']) {
      expect(ids((await find(`q=robot&${filter}`)).body)).toEqual(['2601.00001'])
      expect(ids((await find(filter)).body)).toEqual(['2601.00001'])
    }
    expect((await find('q=robot&since=2026-01-01')).body.items).toHaveLength(6)
    expect((await find('q=robot&since=2025-03-01')).body.items).toHaveLength(7)
  })

  it('sorts by newest and most popular', async () => {
    await addPapers(
      ...manyAbout('robot', 4, { published_at: hoursAgo(500) }),
      paper('2601.00001', { title: 'robot', votes: 90, published_at: hoursAgo(900) }),
      paper('2601.00002', { title: 'robot', votes: 10, published_at: hoursAgo(1) }),
    )
    expect(ids((await find('q=robot&sort=new')).body)[0]).toBe('2601.00002')
    expect(ids((await find('q=robot&sort=popular')).body).slice(0, 2)).toEqual(['2601.00001', '2601.00002'])
  })

  it('pages through all results without repeats', async () => {
    await addPapers(...manyAbout('robot', 45))
    const seen: string[] = []
    let cursor: string | null = ''
    let pages = 0
    while (cursor !== null) {
      const { body } = await find(`q=robot${cursor && `&cursor=${cursor}`}`)
      seen.push(...ids(body))
      cursor = body.next_cursor
      pages++
    }
    expect(pages).toBe(3)
    expect(new Set(seen).size).toBe(45)
  })

  it('returns nothing for an empty search and refuses bad parameters', async () => {
    await addPapers(paper('2601.00001'))
    expect((await find('')).body).toEqual({ items: [], next_cursor: null, source: 'index' })
    for (const bad of ['q=a&topic=cooking', 'q=a&sort=random', 'q=a&since=last-week', 'q=a&since=2026-02-31', 'q=a&cursor=@@@', `q=a&cursor=${btoa('{"o":-5}')}`, `q=${'a'.repeat(301)}`]) {
      const { status, body } = await find(bad)
      expect(status, bad).toBe(400)
      expect(body.error.message).toBeTruthy()
    }
  })

  it('stops one address from searching without end', { timeout: 15_000 }, async () => {
    await sameMinute()
    const headers = { 'cf-connecting-ip': '192.0.2.44' }
    const replies = await Promise.all(Array.from({ length: 160 }, () => json('/api/suggest?q=robot', { headers })))
    expect(replies.some((r) => r.status === 429)).toBe(true)
  })
})

describe('search by id or link', () => {
  it('understands ids and links', () => {
    for (const text of [
      '1706.03762', ' arXiv:1706.03762v7 ', 'https://arxiv.org/abs/1706.03762', 'arxiv.org/pdf/1706.03762v2.pdf', 'http://www.arxiv.org/pdf/1706.03762',
      'https://huggingface.co/papers/1706.03762?x=1', 'https://www.alphaxiv.org/abs/1706.03762#top', 'https://arxiv.org/html/1706.03762v7/',
    ]) {
      expect(idFromQuery(text), text).toBe('1706.03762')
    }
    expect(idFromQuery('https://arxiv.org/abs/hep-th/9901001v1')).toBe('hep-th/9901001')
    expect(idFromQuery('math.GT/0309136')).toBe('math.GT/0309136')
    for (const text of ['attention', '1706', 'https://evil.example/abs/1706.03762', '1706.03762 attention']) expect(idFromQuery(text), text).toBeNull()
  })

  it('goes straight to the paper, also when only Hugging Face has it', async () => {
    await addPapers(paper('2601.00001'))
    expect((await find(q('https://arxiv.org/abs/2601.00001v2'))).body).toMatchObject({ source: 'id', items: [{ id: '2601.00001' }] })
    mockHuggingFace(() => hfPaper('1706.03762'))
    expect((await find('q=1706.03762')).body).toMatchObject({ source: 'id', items: [{ id: '1706.03762' }] })
    mockHuggingFace(() => new Response('{}', { status: 404 }))
    expect((await find('q=1706.09999')).body).toEqual({ source: 'id', items: [], next_cursor: null })
  })
})

describe('search on Hugging Face', () => {
  const reply = (...found: string[]) => found.map((id) => ({ paper: hfPaper(id), numComments: 2 }))

  it('fills up a short result, adds the papers and remembers the answer', async () => {
    await addPapers(paper('2601.00001', { title: 'Walking robot' }))
    const outside = mockHuggingFace((url) => {
      expect(url.pathname).toBe('/api/papers/search')
      expect(url.searchParams.get('q')).toBe('Walking  robot')
      return reply('2601.00001', '2503.00001', '2503.00002')
    })
    const first = await find(q('Walking  robot'))
    expect(ids(first.body)).toEqual(['2601.00001', '2503.00001', '2503.00002'])
    expect(first.body.source).toBe('huggingface')
    expect(first.body.items[0].title).toBe('Walking robot') // our own copy is not overwritten
    expect(first.body.items[1]).toMatchObject({ votes: 7, comments: 2 })
    await find(q('walking robot'))
    expect(outside).toHaveBeenCalledTimes(1)
    expect((await json('/api/papers/2503.00002')).status).toBe(200)
  })

  it('applies the filters to those papers too', async () => {
    mockHuggingFace(() => reply('2503.00001'))
    expect((await find('q=robot&topic=robotics')).body.items).toHaveLength(1)
    expect((await find('q=robot&topic=audio')).body.items).toHaveLength(0)
    expect((await find('q=robot&since=2026-06-01')).body.items).toHaveLength(0)
  })

  it('is not asked when we have enough, or when only videos are wanted', async () => {
    const outside = mockHuggingFace(() => reply())
    await find('q=robot&has_video=1')
    await addPapers(...manyAbout('robot'))
    await find('q=robot')
    expect(outside).not.toHaveBeenCalled()
  })

  it.each([
    ['fails', () => new Response('', { status: 500 })],
    ['is unreachable', () => Promise.reject(new Error('network'))],
    ['sends something else', () => ({ error: 'hello' })],
    ['sends broken entries', () => [null, {}, { paper: null }, { paper: { id: 'x' } }].filter((x) => x !== null)],
  ])('still returns our results when it %s', async (_name, broken) => {
    await addPapers(paper('2601.00001', { title: 'robot' }))
    mockHuggingFace(broken)
    const { status, body } = await find('q=robot')
    expect(status).toBe(200)
    expect(ids(body)).toEqual(['2601.00001'])
    expect(body.source).toBe('index')
  })

  it('gives up when it is slow', async () => {
    const outside = mockHuggingFace(() => [])
    outside.mockImplementation((_input, init) => {
      const signal = init?.signal
      return new Promise((_resolve, refuse) => signal?.addEventListener('abort', () => refuse(signal.reason)))
    })
    const started = Date.now()
    expect((await find('q=robot')).status).toBe(200)
    expect(Date.now() - started).toBeLessThan(5000)
  })

  it('is asked at most 20 times a minute for one address, and search goes on without it', { timeout: 15_000 }, async () => {
    await sameMinute()
    const outside = mockHuggingFace(() => [])
    const headers = { 'cf-connecting-ip': '192.0.2.45' }
    for (let i = 0; i < 25; i++) expect((await json(`/api/search?q=robot${i}`, { headers })).status).toBe(200)
    expect(outside.mock.calls.length).toBeLessThanOrEqual(20)
  })

  it('starts over after 24 hours', async () => {
    const outside = mockHuggingFace(() => [])
    await find('q=robot')
    const row = await env.DB.prepare('SELECT expires_at FROM search_cache').first<{ expires_at: string }>()
    const hours = (Date.parse(row?.expires_at ?? '') - Date.now()) / 3600_000
    expect(hours).toBeGreaterThan(23.9)
    expect(hours).toBeLessThanOrEqual(24)
    await env.DB.prepare('UPDATE search_cache SET expires_at = ?').bind(hoursAgo(0.1)).run()
    await find('q=robot')
    expect(outside).toHaveBeenCalledTimes(2)
  })
})

describe('suggestions', () => {
  it('match titles from the start of words at every typed length', async () => {
    await addPapers(paper('2601.00001', { title: 'Attention Is All You Need' }), paper('2601.00002', { title: 'Other', abstract: 'attention' }))
    for (const text of ['at', 'atte', 'attent', 'attenti', 'attention', 'ATTENTION IS', 'you ne']) {
      const { body } = await json(`/api/suggest?${q(text)}`)
      expect(body.items, text).toEqual([{ id: '2601.00001', title: 'Attention Is All You Need' }])
    }
    expect((await json('/api/suggest?q=attentive')).body.items).toEqual([])
    expect((await json('/api/suggest?q=a')).body.items).toEqual([])
    expect((await json('/api/suggest')).body.items).toEqual([])
  })

  it('return at most eight, hottest first', async () => {
    await addPapers(...manyAbout('robot', 12), paper('2601.00001', { title: 'robot', votes: 99 }))
    const { body } = await json('/api/suggest?q=rob')
    expect(body.items).toHaveLength(8)
    expect(body.items[0].id).toBe('2601.00001')
  })
})
