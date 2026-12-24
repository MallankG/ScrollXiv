import { FEED_FRESH_MS, MAX_API, MAX_IMAGES, MAX_VIDEOS, readRange, strategyFor } from './strategy'

declare const __PRECACHE__: string[]
declare const __VERSION__: string

// The DOM types and the worker types can not be loaded together, so the few parts we use are described here.
type ExtendableEvent = Event & { waitUntil(promise: Promise<unknown>): void }
type FetchEvent = ExtendableEvent & { request: Request; respondWith(response: Promise<Response>): void }
type MessageEventLike = ExtendableEvent & { data: unknown }
type WorkerScope = {
  location: Location
  clients: { claim(): Promise<void> }
  skipWaiting(): Promise<void>
  addEventListener(type: 'install' | 'activate', listener: (event: ExtendableEvent) => void): void
  addEventListener(type: 'fetch', listener: (event: FetchEvent) => void): void
  addEventListener(type: 'message', listener: (event: MessageEventLike) => void): void
}
const worker = self as unknown as WorkerScope

const APP = `app-${__VERSION__}`
const VIDEOS = 'videos-1'
const IMAGES = 'images-1'
const API = 'api-1'
const SAVED_AT = 'x-saved-at'

worker.addEventListener('install', (event) => {
  event.waitUntil(caches.open(APP).then((cache) => cache.addAll(__PRECACHE__)).then(() => worker.skipWaiting()))
})

worker.addEventListener('activate', (event) => {
  const keep = [APP, VIDEOS, IMAGES, API]
  event.waitUntil(
    caches.keys()
      .then((names) => Promise.all(names.filter((n) => !keep.includes(n)).map((n) => caches.delete(n))))
      .then(() => worker.clients.claim()),
  )
})

worker.addEventListener('fetch', (event) => {
  const { request } = event
  const strategy = strategyFor({
    method: request.method,
    url: request.url,
    mode: request.mode,
    hasAuthorization: request.headers.has('Authorization'),
    origin: worker.location.origin,
  })
  const later = (work: Promise<unknown>) => event.waitUntil(work.catch(() => {}))
  if (strategy === 'page') event.respondWith(page(request))
  else if (strategy === 'app-file') event.respondWith(caches.match(request, { cacheName: APP }).then((hit) => hit ?? fetch(request)))
  else if (strategy === 'video') event.respondWith(video(request))
  else if (strategy === 'image') event.respondWith(image(request, later))
  else if (strategy === 'feed') event.respondWith(feed(request, later))
  else if (strategy === 'data') event.respondWith(data(request, later))
})

worker.addEventListener('message', (event) => {
  const message = event.data as { type?: string; url?: string } | null
  if (message?.type !== 'keep-video' || !message.url) return
  const url = new URL(message.url, worker.location.origin)
  if (url.origin === worker.location.origin && url.pathname.startsWith('/media/')) event.waitUntil(keepVideo(url.href).catch(() => {}))
})

/** The newest page when there is a connection, the stored app otherwise. Also when the daily limit is used up. */
async function page(request: Request): Promise<Response> {
  const stored = () => caches.match('/', { cacheName: APP })
  try {
    const response = await fetch(request)
    if (response.status !== 429 && response.status < 500) return response
    return (await stored()) ?? response
  } catch (error) {
    const hit = await stored()
    if (hit) return hit
    throw error
  }
}

async function video(request: Request): Promise<Response> {
  const cache = await caches.open(VIDEOS)
  const hit = await cache.match(request.url)
  if (!hit) return fetch(request)
  const range = request.headers.get('Range')
  if (!range) return hit
  const body = await hit.blob()
  const part = readRange(range, body.size)
  if (!part) return new Response(null, { status: 416, headers: { 'Content-Range': `bytes */${body.size}` } })
  return new Response(body.slice(part.start, part.end + 1), {
    status: 206,
    headers: {
      'Content-Type': hit.headers.get('Content-Type') ?? 'video/mp4',
      'Content-Length': String(part.end - part.start + 1),
      'Content-Range': `bytes ${part.start}-${part.end}/${body.size}`,
      'Accept-Ranges': 'bytes',
    },
  })
}

/** Stores a whole video someone is really watching. The newest five are kept. */
async function keepVideo(url: string): Promise<void> {
  const cache = await caches.open(VIDEOS)
  const known = await cache.match(url)
  // Storing it again moves it to the end, so the least recently watched one is dropped first.
  const response = known ?? (await fetch(url))
  if (response.status !== 200) return
  if (known) await cache.delete(url)
  await cache.put(url, response)
  await trim(cache, MAX_VIDEOS)
}

async function image(request: Request, later: (work: Promise<unknown>) => void): Promise<Response> {
  const cache = await caches.open(IMAGES)
  const hit = await cache.match(request)
  if (hit) return hit
  const response = await fetch(request)
  if (response.status === 200) later(put(cache, request, response.clone(), MAX_IMAGES))
  return response
}

/** Feeds up to an hour old are shown at once and refreshed behind the scenes. */
async function feed(request: Request, later: (work: Promise<unknown>) => void): Promise<Response> {
  const cache = await caches.open(API)
  const hit = await cache.match(request)
  if (hit && Date.now() - Number(hit.headers.get(SAVED_AT)) < FEED_FRESH_MS) {
    later(fetch(request).then((fresh) => (fresh.ok ? put(cache, request, fresh, MAX_API) : undefined)))
    return hit
  }
  return newestOrStored(request, cache, hit, later)
}

async function data(request: Request, later: (work: Promise<unknown>) => void): Promise<Response> {
  const cache = await caches.open(API)
  return newestOrStored(request, cache, await cache.match(request), later)
}

async function newestOrStored(request: Request, cache: Cache, hit: Response | undefined, later: (work: Promise<unknown>) => void): Promise<Response> {
  try {
    const response = await fetch(request)
    if (response.ok) later(put(cache, request, response.clone(), MAX_API))
    else if (hit && (response.status === 429 || response.status >= 500)) return hit
    return response
  } catch (error) {
    if (hit) return hit
    throw error
  }
}

async function put(cache: Cache, request: Request, response: Response, max: number): Promise<void> {
  const headers = new Headers(response.headers)
  headers.set(SAVED_AT, String(Date.now()))
  await cache.delete(request)
  await cache.put(request, new Response(await response.blob(), { status: response.status, headers }))
  await trim(cache, max)
}

/** Drops the oldest entries. Cache keys come back in the order they were stored. */
async function trim(cache: Cache, max: number): Promise<void> {
  const keys = await cache.keys()
  await Promise.all(keys.slice(0, Math.max(0, keys.length - max)).map((key) => cache.delete(key)))
}
