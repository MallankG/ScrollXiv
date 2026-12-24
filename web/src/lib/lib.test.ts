import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError } from './api'
import { EventQueue } from './events'
import { Gestures } from './gestures'
import { parseRoute } from './router'
import { createSavedStore } from './store'
import { arxivId, authorLine, clock, freshDate, safeUrl, shortNumber, timeAgo } from './text'
import { cueAt, parseVtt } from './vtt'
import { WatchTracker } from './watch'

describe('captions', () => {
  const cues = parseVtt('\uFEFFWEBVTT\r\n\r\nNOTE hi\r\n\r\n1\r\n00:01.000 --> 00:02.500 align:start\r\n<v Ada>One &amp; two</v>\r\nlines\r\n\r\n01:00:00.000 --> 01:00:01.000\r\nLate\r\n\r\nbad --> worse\r\nx')
  it('reads times, tags, settings and entities', () => {
    expect(cues).toEqual([{ start: 1, end: 2.5, text: 'One & two lines' }, { start: 3600, end: 3601, text: 'Late' }])
  })
  it('finds the cue for a moment', () => {
    expect(cueAt(cues, 1)?.text).toBe('One & two lines')
    expect(cueAt(cues, 2.5)).toBeNull()
  })
})

describe('watching', () => {
  const play = (t: WatchTracker, from: number, to: number) => {
    const events = []
    for (let s = from; s <= to; s += 0.5) events.push(...t.update(s, 20))
    return events
  }
  it('reports start, half and finish once each', () => {
    const t = new WatchTracker()
    expect(play(t, 0, 20)).toEqual(['start', 'half', 'finish'])
    t.looped()
    expect(play(t, 0, 20)).toEqual([])
    expect(t.watched).toBe(40)
  })
  it('does not count skipping ahead as watching', () => {
    const t = new WatchTracker()
    expect(play(t, 0, 1)).toEqual(['start'])
    expect(play(t, 18, 20)).toEqual([])
    expect(t.watched).toBe(3)
  })
})

describe('gestures', () => {
  beforeEach(() => void vi.useFakeTimers())
  afterEach(() => void vi.useRealTimers())
  const setup = () => {
    const log: string[] = []
    const g = new Gestures({
      tap: () => log.push('tap'), doubleTap: (x, y) => log.push(`double ${x},${y}`),
      holdStart: () => log.push('hold'), holdEnd: () => log.push('release'), swipeLeft: () => log.push('left'),
    })
    return { g, log }
  }
  it('one tap', () => {
    const { g, log } = setup()
    g.down(5, 5, 1); g.up(6, 5, 1)
    expect(log).toEqual([])
    vi.advanceTimersByTime(300)
    expect(log).toEqual(['tap'])
  })
  it('two quick taps are one double-tap and no tap', () => {
    const { g, log } = setup()
    g.down(5, 5, 1); g.up(5, 5, 1); vi.advanceTimersByTime(100); g.down(7, 8, 2); g.up(7, 8, 2)
    vi.advanceTimersByTime(1000)
    expect(log).toEqual(['double 7,8'])
  })
  it('holding speeds up until released, and is not a tap', () => {
    const { g, log } = setup()
    g.down(5, 5, 1); vi.advanceTimersByTime(500); g.up(5, 5, 1); vi.advanceTimersByTime(500)
    expect(log).toEqual(['hold', 'release'])
  })
  it('swiping left opens details, other directions do nothing', () => {
    const { g, log } = setup()
    const drag = (dx: number, dy: number) => { g.down(200, 200, 1); g.move(200 + dx, 200 + dy, 1); g.up(200 + dx, 200 + dy, 1) }
    drag(100, 0); drag(-80, 70); drag(-30, 0)
    expect(log).toEqual([])
    drag(-100, 20)
    expect(log).toEqual(['left'])
  })
  it('stops when the browser starts to scroll, or the item goes away', () => {
    const { g, log } = setup()
    g.down(5, 5, 1); g.cancel(); vi.advanceTimersByTime(1000)
    g.down(5, 5, 1); g.up(5, 5, 1); g.destroy(); vi.advanceTimersByTime(1000)
    expect(log).toEqual([])
  })
})

describe('usage events', () => {
  beforeEach(() => void vi.useFakeTimers())
  afterEach(() => void vi.useRealTimers())
  it('sends in batches instead of one by one', async () => {
    const send = vi.fn(async () => {})
    const queue = new EventQueue(send, () => true)
    for (let i = 0; i < 24; i++) queue.add('a', 'impression')
    expect(send).not.toHaveBeenCalled()
    queue.add('a', 'half', 12.345)
    expect(send).toHaveBeenCalledOnce()
    expect(send.mock.calls[0]).toEqual([expect.objectContaining({ length: 25 })])
    queue.add('b', 'start')
    await vi.advanceTimersByTimeAsync(30_000)
    expect(send).toHaveBeenLastCalledWith([{ paper_id: 'b', kind: 'start' }])
  })
  it('sends nothing after opting out, not even what was waiting', async () => {
    const send = vi.fn(async () => {})
    let allowed = true
    const queue = new EventQueue(send, () => allowed)
    queue.add('a', 'start')
    allowed = false
    queue.add('a', 'half')
    await queue.flush()
    allowed = true
    await queue.flush()
    expect(send).not.toHaveBeenCalled()
  })
  it('keeps events when offline and drops ones the server refuses', async () => {
    const send = vi.fn(async (_: unknown) => {})
    const queue = new EventQueue(send, () => true)
    send.mockRejectedValueOnce(new ApiError('offline', ''))
    queue.add('a', 'start')
    await queue.flush()
    await queue.flush()
    expect(send).toHaveBeenCalledTimes(2)
    send.mockRejectedValueOnce(new ApiError('invalid', ''))
    queue.add('b', 'start')
    await queue.flush()
    await queue.flush()
    expect(send).toHaveBeenCalledTimes(3)
  })
})

describe('the API client', () => {
  const reply = (status: number, body: unknown) => vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify(body), { status }))
  it.each([[429, 'busy'], [503, 'busy'], [404, 'not_found'], [401, 'unauthorized'], [400, 'invalid'], [500, 'failed']])('%i is "%s"', async (status, problem) => {
    reply(status, { error: { code: 'x', message: 'Because' } })
    await expect(api.candidates()).rejects.toMatchObject({ problem, status, message: 'Because' })
  })
  it('knows when there is no connection, and when a reply is not JSON', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(api.candidates()).rejects.toMatchObject({ problem: 'offline' })
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response('<html>', { status: 503 }))
    await expect(api.candidates()).rejects.toMatchObject({ problem: 'busy' })
  })
  it('builds the addresses from the contract', async () => {
    const fetch = reply(200, {})
    await api.search({ q: 'a&b', topic: 'vision', has_video: true, has_code: false, sort: 'new' }, 'c1')
    expect(fetch.mock.lastCall![0]).toBe('/api/search?q=a%26b&topic=vision&has_video=1&sort=new&cursor=c1')
    fetch.mockResolvedValue(new Response('{}'))
    await api.react('hep-th/9901001', 'device', 'like', true)
    expect(fetch.mock.lastCall![0]).toBe('/api/papers/hep-th%2F9901001/react')
    expect(fetch.mock.lastCall![1]).toMatchObject({ method: 'POST', body: '{"device":"device","kind":"like","on":true}' })
  })
})

describe('pages', () => {
  it.each([
    ['/', 'for-you'], ['/new', 'new'], ['/new/', 'new'], ['/search?q=a', 'search'], ['/saved', 'saved'], ['/settings', 'settings'], ['/admin', 'admin'], ['/nope', 'unknown'], ['/abs/nope', 'unknown'],
  ])('%s', (url, name) => expect(parseRoute(url).name).toBe(name))
  it.each([
    ['/abs/1706.03762', '1706.03762'], ['/abs/1706.03762v5', '1706.03762'], ['/abs/hep-th/9901001', 'hep-th/9901001'], ['/abs/hep-th%2F9901001', 'hep-th/9901001'],
  ])('%s', (url, id) => expect(parseRoute(url)).toEqual({ name: 'paper', id }))
})

describe('text', () => {
  it('finds arXiv ids in what people paste', () => {
    for (const text of ['1706.03762', ' https://arxiv.org/abs/1706.03762v7 ', 'arXiv:1706.03762', 'https://arxiv.org/pdf/1706.03762v2.pdf', 'arxiv.org/abs/1706.03762?context=cs']) {
      expect(arxivId(text), text).toBe('1706.03762')
    }
    expect(arxivId('math.GT/0309136')).toBe('math.GT/0309136')
    for (const text of ['attention', '2024', 'top 1706.03762 papers', '']) expect(arxivId(text), text).toBeNull()
  })
  it('a paper is fresh from the later of its two dates', () => {
    const [early, late] = ['2026-12-01T00:00:00Z', '2026-12-09T00:00:00Z']
    expect(freshDate({ published_at: early, featured_at: late })).toBe(late)
    expect(freshDate({ published_at: late, featured_at: early })).toBe(late)
    expect(freshDate({ published_at: early, featured_at: null })).toBe(early)
  })
  it('writes dates, numbers and names shortly', () => {
    const now = Date.parse('2026-12-24T12:00:00Z')
    expect(['2026-12-24T11:59:00Z', '2026-12-24T11:00:00Z', '2026-12-21T12:00:00Z', '2026-12-10T12:00:00Z', '2017-06-12T00:00:00Z', 'x'].map((d) => timeAgo(d, now)))
      .toEqual(['just now', '1 hour ago', '3 days ago', '2 weeks ago', 'Jun 2017', ''])
    expect([7, 999, 1000, 1540, 12_400, 999_600, 2_000_000].map(shortNumber)).toEqual(['7', '999', '1k', '1.5k', '12k', '1m', '2m'])
    expect(authorLine(['A', 'B'])).toBe('A and B')
    expect(authorLine(['A', 'B', 'C'])).toBe('A and 2 others')
    expect(authorLine(['A', 'B'], 1)).toBe('A and 1 other')
    expect(clock(75.9)).toBe('1:15')
    expect(clock(NaN)).toBe('0:00')
  })
  it('refuses links that could run code', () => {
    expect(safeUrl('javascript:alert(1)')).toBeNull()
    expect(safeUrl('nope')).toBeNull()
    expect(safeUrl('https://github.com/a/b')).toBe('https://github.com/a/b')
  })
})

describe('saved settings', () => {
  it('remembers, follows other tabs, and ignores other versions', () => {
    const store = createSavedStore('k', 2, { a: 1, b: 2 })
    store.set({ a: 5, b: 2 })
    expect(createSavedStore('k', 2, { a: 1, b: 2, c: 3 }).get()).toEqual({ a: 5, b: 2, c: 3 })
    expect(createSavedStore('k', 3, { a: 1 }).get()).toEqual({ a: 1 })
    localStorage.setItem('k', '{"version":2,"value":{"a":9,"b":9}}')
    window.dispatchEvent(new StorageEvent('storage', { key: 'k' }))
    expect(store.get()).toEqual({ a: 9, b: 9 })
  })
  it('says so when the browser is full', () => {
    const full = vi.fn()
    window.addEventListener('scrollxiv:storage-full', full, { once: true })
    const store = createSavedStore('k', 1, { a: 1 })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('full', 'QuotaExceededError') })
    store.set({ a: 2 })
    expect(store.get()).toEqual({ a: 2 })
    expect(full).toHaveBeenCalledOnce()
  })
})
