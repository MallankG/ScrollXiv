/** Decisions of the service worker, kept free of browser APIs so they can be tested. */
export const MAX_VIDEOS = 5
export const MAX_IMAGES = 80
export const MAX_API = 60
export const FEED_FRESH_MS = 60 * 60_000

export type Strategy = 'ignore' | 'page' | 'app-file' | 'video' | 'image' | 'feed' | 'data'
type Asked = { method: string; url: string; mode: string; hasAuthorization: boolean; origin: string }

export function strategyFor({ method, url, mode, hasAuthorization, origin }: Asked): Strategy {
  const { origin: from, pathname } = new URL(url)
  if (method !== 'GET' || from !== origin || hasAuthorization) return 'ignore'
  if (pathname.startsWith('/api/')) {
    if (/^\/api\/(admin|worker|health|suggest|events)(\/|$)/.test(pathname)) return 'ignore'
    return /^\/api\/(feed\/|topics$)/.test(pathname) ? 'feed' : 'data'
  }
  if (pathname.startsWith('/media/')) return pathname.endsWith('.mp4') ? 'video' : 'image'
  if (mode === 'navigate') return 'page'
  return 'app-file'
}

/**
 * Cache Storage refuses partial replies, so whole videos are stored and the part the player asks for is cut out here.
 * Returns null for a range that can not be served.
 */
export function readRange(header: string, size: number): { start: number; end: number } | null {
  const match = /^bytes=(\d*)-(\d*)$/.exec(header.trim())
  if (!match || (!match[1] && !match[2])) return null
  const start = match[1] ? Number(match[1]) : Math.max(0, size - Number(match[2]))
  const end = match[1] && match[2] ? Math.min(Number(match[2]), size - 1) : size - 1
  return start <= end && start < size ? { start, end } : null
}
