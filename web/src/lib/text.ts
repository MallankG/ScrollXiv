import type { Paper } from '../types'

/** arXiv papers often become known days later. This is the date a paper counts as new from. */
export function freshDate(paper: Pick<Paper, 'published_at' | 'featured_at'>): string {
  const { published_at, featured_at } = paper
  return featured_at && Date.parse(featured_at) > Date.parse(published_at) ? featured_at : published_at
}

export function authorLine(authors: string[], max = 2): string {
  if (authors.length <= max) return authors.join(' and ')
  return `${authors[0]} and ${authors.length - 1} ${authors.length === 2 ? 'other' : 'others'}`
}

export function timeAgo(date: string, now = Date.now()): string {
  const time = Date.parse(date)
  if (Number.isNaN(time)) return ''
  const hours = Math.max(0, (now - time) / 3_600_000)
  if (hours < 1) return 'just now'
  if (hours < 24) return count(Math.floor(hours), 'hour')
  const days = Math.floor(hours / 24)
  if (days < 7) return count(days, 'day')
  if (days < 60) return count(Math.floor(days / 7), 'week')
  return new Date(time).toLocaleDateString('en', { month: 'short', year: 'numeric', timeZone: 'UTC' })
}
const count = (n: number, unit: string) => `${n} ${unit}${n === 1 ? '' : 's'} ago`

export function shortNumber(n: number): string {
  if (n < 1000) return String(n)
  if (n < 999_500) return `${trim(n / 1000)}k`
  return `${trim(n / 1_000_000)}m`
}
const trim = (n: number) => (n < 9.95 ? n.toFixed(1).replace(/\.0$/, '') : String(Math.round(n)))

export function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(Number.isFinite(seconds) ? seconds : 0))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** The arXiv id inside an id, an arXiv link or a ScrollXiv link. Version numbers are dropped. */
export function arxivId(text: string): string | null {
  const match = /(?:^|\/|arxiv:)((?:\d{4}\.\d{4,5})|(?:[a-z-]+(?:\.[A-Z]{2})?\/\d{7}))(?:v\d+)?(?:\.pdf)?\/?(?:[?#].*)?$/i.exec(text.trim())
  return match?.[1] ?? null
}

export const arxivUrl = (paper: Pick<Paper, 'id'>) => `https://arxiv.org/abs/${paper.id}`

/** Only http(s) links from outside data become clickable. */
export function safeUrl(url: string | null | undefined): string | null {
  if (!url) return null
  try {
    return ['http:', 'https:'].includes(new URL(url).protocol) ? url : null
  } catch {
    return null
  }
}
