import { env } from 'cloudflare:workers'
import { describe, expect, it } from 'vitest'
import { mixTop, type Entry } from '../src/feeds.ts'
import { reasonFor } from '../src/papers.ts'
import { addPapers, ADMIN, call, dayAgo, hoursAgo, json, paper, post, publishVideo, refreshNow } from './helpers.ts'

type Item = { id: string; topics: string[]; votes: number; reason: string | null; video: { id: string } | null }
const ids = (body: { items: Item[] }) => body.items.map((p) => p.id)
const id = (n: number) => `2601.${String(n).padStart(5, '0')}`

async function allPages(path: string): Promise<string[][]> {
  const pages: string[][] = []
  let cursor: string | null = ''
  while (cursor !== null) {
    const { body }: { body: { items: Item[]; next_cursor: string | null } } = await json(`${path}${cursor && `${path.includes('?') ? '&' : '?'}cursor=${cursor}`}`)
    pages.push(ids(body))
    cursor = body.next_cursor
  }
  return pages
}

describe('the first ten places', () => {
  const entry = (name: string, topic: string | null, votes: number): Entry => ({ id: name, topics: topic ? [topic] : [], votes })

  it('hold at most three papers of one main topic', () => {
    const ranked = [...Array.from({ length: 12 }, (_, i) => entry(`v${i}`, 'vision', 50 - i)), ...['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h'].map((t) => entry(t, t, 1))]
    const { order } = mixTop(ranked)
    expect(order.slice(0, 10).filter((e) => e.topics[0] === 'vision')).toHaveLength(3)
    expect(order).toHaveLength(ranked.length)
    expect(new Set(order).size).toBe(ranked.length)
    expect(order.slice(0, 3).map((e) => e.id)).toEqual(['v0', 'v1', 'v2'])
  })

  it('give two places to papers without votes that share a topic with the hottest', () => {
    const ranked = [
      ...['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i', 'j', 'k'].map((t, i) => entry(`hot-${t}`, t, 90 - i)),
      entry('new-z', 'z', 0), entry('new-b', 'b', 0), entry('new-c', 'c', 0), entry('new-a', 'a', 0),
    ]
    const { order, early } = mixTop(ranked)
    expect([...early]).toEqual(['new-b', 'new-c'])
    expect(order[3]?.id).toBe('new-b')
    expect(order[7]?.id).toBe('new-c')
    expect(order[0]?.id).toBe('hot-a')
  })

  it('work with few papers, one topic, or no votes at all', () => {
    expect(mixTop([]).order).toEqual([])
    const one = Array.from({ length: 6 }, (_, i) => entry(`v${i}`, 'vision', i))
    expect(mixTop(one).order).toHaveLength(6)
    expect(mixTop([entry('x', 'a', 0), entry('y', 'a', 0)]).early.size).toBe(0)
    expect(mixTop(Array.from({ length: 9 }, (_, i) => entry(`n${i}`, null, 1))).order.map((e) => e.id)).toEqual(Array.from({ length: 9 }, (_, i) => `n${i}`))
  })
})

describe('reasons', () => {
  const none = { votes: 0, stars: 0, stars_gained: 0, comments: 0, likes: 0, saves: 0, requests: 0 }
  it.each([
    [{ votes: 120, stars: 5000, stars_gained: 900 }, '120 votes, 900 new stars this week'],
    [{ votes: 1 }, '1 vote'],
    [{ stars: 12345 }, '12,345 GitHub stars'],
    [{ likes: 1, saves: 2, requests: 1 }, '3 likes and saves, 1 video request'],
    [{ comments: 2 }, '2 comments'],
    [{}, null],
  ])('%j reads as %s', (signals, text) => expect(reasonFor({ ...none, ...signals })).toBe(text))
})

describe('New Today', () => {
  it('shows only the last 48 hours, hottest first, and This week shows seven days', async () => {
    await addPapers(
      paper(id(1), { votes: 5, topics: ['vision'] }),
      paper(id(2), { votes: 80, topics: ['audio'] }),
      paper(id(3), { votes: 999, published_at: hoursAgo(49), topics: ['agents'] }),
      paper(id(4), { votes: 999, published_at: hoursAgo(24 * 8), topics: ['agents'] }),
    )
    expect(ids((await json('/api/feed/new')).body)).toEqual([id(2), id(1)])
    expect(new Set(ids((await json('/api/feed/new?tab=week')).body))).toEqual(new Set([id(1), id(2), id(3)]))
  })

  it('uses the date Hugging Face featured a paper when that is later', async () => {
    await addPapers(
      paper(id(1), { published_at: hoursAgo(24 * 5), featured_at: hoursAgo(10), votes: 5 }),
      paper(id(2), { published_at: hoursAgo(24 * 30), featured_at: hoursAgo(24 * 4), votes: 5 }),
      paper(id(3), { published_at: hoursAgo(24 * 30), featured_at: hoursAgo(24 * 9), votes: 5 }),
    )
    const today = await json('/api/feed/new')
    expect(ids(today.body)).toEqual([id(1)])
    expect(today.body.items[0].featured_at).toMatch(/Z$/)
    expect(new Set(ids((await json('/api/feed/new?tab=week')).body))).toEqual(new Set([id(1), id(2)]))
    // All votes of a paper featured this week are new, even when the paper itself is older.
    expect(new Set(ids((await json('/api/feed/new?tab=rising')).body))).toEqual(new Set([id(1), id(2)]))
  })

  it('finds recent papers through the index', async () => {
    const plan = await env.DB.prepare('EXPLAIN QUERY PLAN SELECT id FROM papers WHERE fresh_at >= ?').bind(hoursAgo(48)).all<{ detail: string }>()
    expect(plan.results[0]?.detail).toContain('papers_fresh')
  })

  it('mixes topics, adds early picks and says why', async () => {
    const topics = ['vision', 'audio', 'agents', 'robotics', 'theory', 'science', 'safety', '3d', 'reasoning']
    await addPapers(
      ...Array.from({ length: 6 }, (_, i) => paper(id(i), { votes: 200 - i, topics: ['vision'] })),
      ...topics.slice(1).map((t, i) => paper(id(20 + i), { votes: 50 - i, topics: [t] })),
      paper(id(90), { topics: ['audio', 'vision'] }),
      paper(id(91), { topics: ['evaluation'] }),
    )
    const { body } = await json('/api/feed/new')
    const top: Item[] = body.items.slice(0, 10)
    expect(top.filter((p) => p.topics[0] === 'vision')).toHaveLength(3)
    expect(top[0]?.reason).toBe('200 votes')
    expect(top[3]).toMatchObject({ id: id(90), reason: 'Early pick: new in Speech and audio' })
    expect(top.map((p) => p.id)).not.toContain(id(91))
    expect(body.items).toHaveLength(16)
  })

  it('filters by topic without mixing', async () => {
    await addPapers(...Array.from({ length: 8 }, (_, i) => paper(id(i), { votes: 100 - i, topics: ['vision', 'audio'] })), paper(id(50), { topics: ['theory'] }))
    expect(ids((await json('/api/feed/new?topic=audio')).body)).toEqual(Array.from({ length: 8 }, (_, i) => id(i)))
    expect((await json('/api/feed/new?topic=robotics')).body).toEqual({ items: [], next_cursor: null })
  })

  it('pages without repeats, also when the ranking changes between pages', async () => {
    await addPapers(...Array.from({ length: 45 }, (_, i) => paper(id(i), { votes: 100 - i, topics: [] })))
    const pages = await allPages('/api/feed/new')
    expect(pages.map((p) => p.length)).toEqual([20, 20, 5])
    expect(new Set(pages.flat()).size).toBe(45)

    const first = await json('/api/feed/new')
    await addPapers(paper(id(99), { votes: 5000 }))
    await refreshNow()
    const second = await json(`/api/feed/new?cursor=${first.body.next_cursor}`)
    expect(ids(second.body)[0]).toBe(id(20))
  })

  it('refuses unknown tabs, topics and cursors', async () => {
    for (const query of ['tab=best', 'topic=cooking', 'cursor=abc', `cursor=${btoa('{"o":"1","id":1}')}`]) {
      expect((await json(`/api/feed/new?${query}`)).status, query).toBe(400)
    }
  })

  it('is kept for ten minutes and rebuilt after a refresh', async () => {
    await addPapers(paper(id(1)))
    await json('/api/feed/new')
    await addPapers(paper(id(2)))
    expect((await json('/api/feed/new')).body.items).toHaveLength(1)
    await refreshNow()
    expect((await json('/api/feed/new')).body.items).toHaveLength(2)
  })
})

describe('Rising', () => {
  it('orders by what was gained in seven days, not by totals', async () => {
    const old = { published_at: hoursAgo(24 * 60) }
    await addPapers(
      paper(id(1), { ...old, votes: 5000 }), // famous but quiet
      paper(id(2), { ...old, votes: 130 }),
      paper(id(3), { ...old, votes: 20, stars: 2000 }),
      paper(id(4), { votes: 10 }), // published this week, so all votes are new
    )
    const snapshot = env.DB.prepare('INSERT INTO paper_stats VALUES (?, ?, ?, 0, ?)')
    await env.DB.batch([snapshot.bind(id(1), dayAgo(5), 5000, 0), snapshot.bind(id(2), dayAgo(5), 100, 0), snapshot.bind(id(3), dayAgo(5), 20, 1000)])
    await refreshNow()
    const { body } = await json('/api/feed/new?tab=rising')
    expect(ids(body)).toEqual([id(3), id(2), id(4)])
    expect(body.items.map((p: Item) => p.reason)).toEqual(['1,000 new stars this week', '30 new votes this week', '10 new votes this week'])
  })
})

describe('the video feed', () => {
  it('lists every published video from the database, newest first', async () => {
    await addPapers(...Array.from({ length: 23 }, (_, i) => paper(id(i), { topics: [i % 2 ? 'audio' : 'vision'] })))
    for (let i = 0; i < 23; i++) await publishVideo(id(i))
    // Some share a publishing time, which must not make the pages skip or repeat.
    await env.DB.prepare(`UPDATE videos SET published_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-' || (CAST(substr(paper_id, 6) AS INTEGER) / 4) || ' hours')`).run()
    const pages = await allPages('/api/feed/videos')
    expect(pages.map((p) => p.length)).toEqual([20, 3])
    expect(new Set(pages.flat()).size).toBe(23)
    expect(new Set(pages[0]?.slice(0, 4))).toEqual(new Set([id(0), id(1), id(2), id(3)]))
    expect((await allPages('/api/feed/videos?topic=audio')).flat()).toHaveLength(11)
    expect((await json('/api/feed/videos?cursor=!!')).status).toBe(400)
  })
})

describe('candidates', () => {
  const embedding = 'C'.repeat(512)

  it('put videos first and carry embeddings and quality', async () => {
    await addPapers(paper(id(1), { votes: 500 }), paper(id(2), { embedding }), paper(id(3)))
    await publishVideo(id(2))
    await env.DB.prepare('UPDATE papers SET starts = 10, finishes = 8 WHERE id = ?').bind(id(2)).run()
    const { body } = await json('/api/feed/candidates')
    expect(body.dim).toBe(384)
    expect(Date.parse(body.generated_at)).toBeGreaterThan(Date.now() - 60_000)
    expect(ids(body)).toEqual([id(2), id(1), id(3)])
    expect(body.items[0]).toMatchObject({ embedding, quality: 0.67, video: { width: 1080 } })
    expect(body.items[1]).toMatchObject({ embedding: null, quality: 0.4, video: null })
  })

  it('hold at most 300', async () => {
    for (let at = 0; at < 320; at += 40) await addPapers(...Array.from({ length: 40 }, (_, i) => paper(id(at + i), { votes: at + i, embedding })))
    const { body } = await json('/api/feed/candidates')
    expect(body.items).toHaveLength(300)
    expect(body.items[0].votes).toBe(319)
  })

  it('are stored in R2, support ETag, and change after an approval', async () => {
    await addPapers(paper(id(1)))
    const first = await call('/api/feed/candidates')
    await first.text()
    const etag = first.headers.get('etag') ?? ''
    expect(etag).toBeTruthy()
    const again = await call('/api/feed/candidates', { headers: { 'If-None-Match': etag } })
    expect(again.status).toBe(304)
    await publishVideo(id(1))
    const changed = await json('/api/feed/candidates', { headers: { 'If-None-Match': etag } })
    expect(changed.status).toBe(200)
    expect(changed.body.items[0].video).toBeTruthy()
  })

  it('lose a video as soon as it is taken down', async () => {
    await addPapers(paper(id(1)))
    const video = await publishVideo(id(1))
    expect((await json('/api/feed/candidates')).body.items[0].video).toBeTruthy()
    await post(`/api/admin/videos/${video.id}/reject`, { note: 'wrong' }, ADMIN)
    expect((await json('/api/feed/candidates')).body.items[0].video).toBeNull()
    expect((await json('/api/feed/videos')).body.items).toEqual([])
  })
})
