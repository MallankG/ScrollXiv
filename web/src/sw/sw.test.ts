import { beforeEach, describe, expect, it, vi } from 'vitest'
import { FEED_FRESH_MS, MAX_VIDEOS, readRange, strategyFor } from './strategy'

const origin = 'https://app.test'
const ask = (path: string, over = {}) => strategyFor({ method: 'GET', url: origin + path, mode: 'cors', hasAuthorization: false, origin, ...over })

describe('what gets stored', () => {
  it.each([
    ['/api/feed/candidates', 'feed'], ['/api/feed/new?tab=today', 'feed'], ['/api/topics', 'feed'], ['/api/papers/1706.03762', 'data'], ['/api/search?q=a', 'data'],
    ['/api/admin/review', 'ignore'], ['/api/admin', 'ignore'], ['/api/worker/jobs', 'ignore'], ['/api/events', 'ignore'], ['/api/suggest?q=a', 'ignore'], ['/api/health', 'ignore'],
    ['/media/a.mp4', 'video'], ['/media/a.jpg', 'image'], ['/media/a.vtt', 'image'], ['/assets/index.js', 'app-file'],
  ])('%s: %s', (path, expected) => expect(ask(path)).toBe(expected))
  it('never touches anything with a token, a write, or another site', () => {
    expect(ask('/api/feed/new', { hasAuthorization: true })).toBe('ignore')
    expect(ask('/api/papers/1/react', { method: 'POST' })).toBe('ignore')
    expect(ask('', { url: 'https://other.test/media/a.mp4' })).toBe('ignore')
    expect(ask('/abs/1706.03762', { mode: 'navigate' })).toBe('page')
  })
})

describe('ranges', () => {
  it.each([
    ['bytes=0-', { start: 0, end: 99 }], ['bytes=10-19', { start: 10, end: 19 }], ['bytes=90-500', { start: 90, end: 99 }], ['bytes=-10', { start: 90, end: 99 }],
    ['bytes=100-', null], ['bytes=9-3', null], ['bytes=-', null], ['bytes=0-1,5-6', null], ['items=0-1', null],
  ])('%s', (header, expected) => expect(readRange(header, 100)).toEqual(expected))
})

/** The parts of Cache Storage the worker uses. Like the real one it refuses partial replies. */
class FakeCache {
  readonly map = new Map<string, Response>()
  private key = (r: Request | string) => (typeof r === 'string' ? new URL(r, origin).href : r.url)
  async match(r: Request | string) { return this.map.get(this.key(r))?.clone() }
  async put(r: Request | string, response: Response) {
    if (response.status === 206) throw new TypeError('Partial response')
    this.map.set(this.key(r), response)
  }
  async delete(r: Request | string) { return this.map.delete(this.key(r)) }
  async keys() { return [...this.map.keys()].map((url) => new Request(url)) }
  async addAll(urls: string[]) { for (const url of urls) await this.put(url, new Response(`app ${url}`)) }
}

describe('the service worker', () => {
  let stores: Map<string, FakeCache>
  let handlers: Record<string, (event: never) => void>
  let network: ReturnType<typeof vi.fn<(r: Request | string) => Promise<Response>>>

  beforeEach(async () => {
    stores = new Map([['old-stuff', new FakeCache()]])
    handlers = {}
    network = vi.fn(async (r) => new Response(`net ${new URL(typeof r === 'string' ? r : r.url).pathname}`))
    const open = async (name: string) => stores.get(name) ?? stores.set(name, new FakeCache()).get(name)!
    vi.stubGlobal('caches', {
      open, keys: async () => [...stores.keys()], delete: async (n: string) => stores.delete(n),
      match: async (r: Request | string, { cacheName }: { cacheName: string }) => (await open(cacheName)).match(r),
    })
    vi.stubGlobal('fetch', network)
    vi.stubGlobal('__PRECACHE__', ['/', '/assets/a.js'])
    vi.stubGlobal('__VERSION__', 'v1')
    vi.stubGlobal('self', {
      location: { origin }, clients: { claim: async () => {} }, skipWaiting: async () => {},
      addEventListener: (type: string, handler: (event: never) => void) => (handlers[type] = handler),
    })
    vi.resetModules()
    await import('./sw')
    await fire('install')
    await fire('activate')
  })

  async function fire(type: string, extra: object = {}): Promise<Response | undefined> {
    const waits: Promise<unknown>[] = []
    let response: Promise<Response> | undefined
    handlers[type]!({ ...extra, waitUntil: (p: Promise<unknown>) => waits.push(p), respondWith: (r: Promise<Response>) => (response = r) } as never)
    const result = await response
    for (let i = 0; i < waits.length; i++) await waits[i]
    return result
  }
  const get = (path: string, headers: Record<string, string> = {}, mode = 'cors') => {
    const request = new Request(origin + path, { headers })
    Object.defineProperty(request, 'mode', { value: mode })
    return fire('fetch', { request })
  }
  const keep = (path: string) => fire('message', { data: { type: 'keep-video', url: path } })
  const text = async (r: Promise<Response | undefined>) => (await r)?.text()

  it('stores the app and removes older versions', async () => {
    expect([...stores.keys()]).toEqual(['app-v1'])
    network.mockRejectedValue(new TypeError('offline'))
    expect(await text(get('/assets/a.js'))).toBe('app /assets/a.js')
  })

  it('opens any page offline, and when the daily limit is used up', async () => {
    expect(await text(get('/new', {}, 'navigate'))).toBe('net /new')
    network.mockResolvedValueOnce(new Response('limit', { status: 429 }))
    expect(await text(get('/new', {}, 'navigate'))).toBe('app /')
    network.mockRejectedValueOnce(new TypeError('offline'))
    expect(await text(get('/abs/1706.03762', {}, 'navigate'))).toBe('app /')
  })

  it('shows a stored feed at once, refreshes it, and stops after an hour', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    network.mockResolvedValueOnce(new Response('one')).mockResolvedValueOnce(new Response('two')).mockResolvedValueOnce(new Response('three'))
    expect(await text(get('/api/feed/new'))).toBe('one')
    expect(await text(get('/api/feed/new'))).toBe('one')
    vi.setSystemTime(Date.now() + FEED_FRESH_MS + 1)
    expect(await text(get('/api/feed/new'))).toBe('three')
    vi.useRealTimers()
  })

  it('falls back to stored papers when offline or busy, but passes real errors on', async () => {
    network.mockResolvedValueOnce(new Response('paper'))
    await get('/api/papers/1')
    network.mockRejectedValueOnce(new TypeError('offline'))
    expect(await text(get('/api/papers/1'))).toBe('paper')
    network.mockResolvedValueOnce(new Response('busy', { status: 503 }))
    expect(await text(get('/api/papers/1'))).toBe('paper')
    network.mockResolvedValueOnce(new Response('gone', { status: 404 }))
    expect((await get('/api/papers/1'))!.status).toBe(404)
    network.mockResolvedValueOnce(new Response('busy', { status: 503 }))
    expect((await get('/api/papers/2'))!.status).toBe(503)
  })

  it('leaves admin requests completely alone', async () => {
    expect(await get('/api/admin/review', { Authorization: 'Bearer x' })).toBeUndefined()
    expect(await get('/api/admin/review')).toBeUndefined()
    expect(network).not.toHaveBeenCalled()
  })

  it('stores whole videos, cuts ranges out of them, and never stores a partial reply', async () => {
    network.mockResolvedValueOnce(new Response('0123', { status: 206 }))
    expect((await get('/media/a.mp4', { Range: 'bytes=0-3' }))!.status).toBe(206)
    expect((await stores.get('videos-1')?.keys())?.length ?? 0).toBe(0)

    network.mockResolvedValueOnce(new Response('0123456789', { headers: { 'Content-Type': 'video/mp4' } }))
    await keep('/media/a.mp4')
    network.mockRejectedValue(new TypeError('offline'))
    const part = (await get('/media/a.mp4', { Range: 'bytes=2-5' }))!
    expect(part.status).toBe(206)
    expect(part.headers.get('Content-Range')).toBe('bytes 2-5/10')
    expect(await part.text()).toBe('2345')
    expect((await get('/media/a.mp4', { Range: 'bytes=50-' }))!.status).toBe(416)
    expect(await text(get('/media/a.mp4'))).toBe('0123456789')
  })

  it('keeps the five videos watched last', async () => {
    for (const name of ['1', '2', '3', '4', '5']) await keep(`/media/${name}.mp4`)
    await keep('/media/1.mp4')
    await keep('/media/6.mp4')
    const names = (await stores.get('videos-1')!.keys()).map((r) => r.url.slice(-5, -4))
    expect(names).toHaveLength(MAX_VIDEOS)
    expect(names).toEqual(['3', '4', '5', '1', '6'])
    await fire('message', { data: { type: 'keep-video', url: 'https://other.test/media/x.mp4' } })
    expect(await stores.get('videos-1')!.keys()).toHaveLength(MAX_VIDEOS)
  })
})
