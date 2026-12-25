import { useSyncExternalStore, type MouseEvent } from 'react'
import { arxivId } from './text'

export type Route =
  | { name: 'for-you' | 'new' | 'saved' | 'settings' | 'admin' | 'unknown' }
  | { name: 'search'; params: URLSearchParams }
  | { name: 'paper'; id: string }

const CHANGE = 'scrollxiv:navigate'

export function parseRoute(url: string): Route {
  const { pathname, searchParams } = new URL(url, 'http://localhost')
  const path = pathname.replace(/\/+$/, '') || '/'
  if (path === '/') return { name: 'for-you' }
  if (path === '/search') return { name: 'search', params: searchParams }
  if (path === '/new' || path === '/saved' || path === '/settings' || path === '/admin') {
    return { name: path.slice(1) as 'new' | 'saved' | 'settings' | 'admin' }
  }
  if (path.startsWith('/abs/')) {
    const id = arxivId(decode(path.slice(5)))
    if (id) return { name: 'paper', id }
  }
  return { name: 'unknown' }
}

const decode = (text: string) => {
  try {
    return decodeURIComponent(text)
  } catch {
    return text
  }
}

export function navigate(to: string, { replace = false } = {}): void {
  if (replace) history.replaceState(history.state, '', to)
  else history.pushState({ inApp: true }, '', to)
  window.dispatchEvent(new Event(CHANGE))
}

/** Goes back inside the app, or to `fallback` when this page was the first one opened. */
export function goBack(fallback: string): void {
  if ((history.state as { inApp?: boolean } | null)?.inApp) history.back()
  else navigate(fallback, { replace: true })
}

const subscribe = (listener: () => void) => {
  window.addEventListener('popstate', listener)
  window.addEventListener(CHANGE, listener)
  return () => {
    window.removeEventListener('popstate', listener)
    window.removeEventListener(CHANGE, listener)
  }
}
export const useLocation = () => useSyncExternalStore(subscribe, () => location.pathname + location.search)

/** Props for a real link that changes the page without a reload. */
export const link = (to: string) => ({
  href: to,
  onClick(event: MouseEvent) {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return
    event.preventDefault()
    navigate(to)
  },
})
