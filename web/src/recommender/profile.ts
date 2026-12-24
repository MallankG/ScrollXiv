import type { Paper } from '../types'

export type SignalKind = 'save' | 'finish' | 'like' | 'open_paper' | 'half' | 'skip' | 'not_interested'

export const POINTS: Record<SignalKind, number> = {
  save: 3,
  finish: 3,
  like: 2,
  open_paper: 2,
  half: 1,
  skip: -1,
  not_interested: -4,
}

export const HALF_LIFE_DAYS = 14
const DAY = 86_400_000
const MAX_SIGNALS = 400
const MAX_SEEN = 4000

/** One thing the viewer did. Keeps enough about the paper to work after it leaves the candidate file. */
export type Signal = {
  id: string
  kind: SignalKind
  at: number
  title: string
  topics: string[]
  embedding: string | null
}

export type Profile = { signals: Signal[]; seen: string[] }

type SignalPaper = Pick<Paper, 'id' | 'title' | 'topics'> & { embedding?: string | null }

export const emptyProfile = (): Profile => ({ signals: [], seen: [] })

/** Adds a signal. The same action on the same paper counts once, and finishing replaces "half watched". */
export function addSignal(profile: Profile, paper: SignalPaper, kind: SignalKind, at: number): Profile {
  const finished = profile.signals.some((s) => s.id === paper.id && s.kind === 'finish')
  if (kind === 'half' && finished) return profile
  const kept = profile.signals.filter(
    (s) => s.id !== paper.id || (s.kind !== kind && !(kind === 'finish' && s.kind === 'half')),
  )
  const signal: Signal = {
    id: paper.id,
    kind,
    at,
    title: paper.title,
    topics: paper.topics,
    embedding: paper.embedding ?? null,
  }
  return { ...profile, signals: [...kept, signal].slice(-MAX_SIGNALS) }
}

export function removeSignal(profile: Profile, id: string, kind: SignalKind): Profile {
  return { ...profile, signals: profile.signals.filter((s) => s.id !== id || s.kind !== kind) }
}

export function markSeen(profile: Profile, id: string): Profile {
  if (profile.seen.includes(id)) return profile
  return { ...profile, seen: [...profile.seen, id].slice(-MAX_SEEN) }
}

export function decayedPoints(signal: Signal, now: number): number {
  const age = Math.max(0, now - signal.at) / DAY
  return POINTS[signal.kind] * 0.5 ** (age / HALF_LIFE_DAYS)
}

export type PaperWeight = {
  id: string
  title: string
  topics: string[]
  embedding: string | null
  weight: number
  /** The most positive action, used to explain a recommendation. */
  kind: SignalKind
}

/** Adds up all signals per paper. */
export function weighPapers(profile: Profile, now: number): PaperWeight[] {
  const byId = new Map<string, PaperWeight>()
  const strongest = new Map<string, number>()
  for (const signal of profile.signals) {
    const points = decayedPoints(signal, now)
    const entry = byId.get(signal.id)
    if (!entry) {
      byId.set(signal.id, { ...pickPaper(signal), weight: points, kind: signal.kind })
      strongest.set(signal.id, points)
      continue
    }
    entry.weight += points
    entry.embedding ??= signal.embedding
    if (points > strongest.get(signal.id)!) {
      strongest.set(signal.id, points)
      entry.kind = signal.kind
    }
  }
  return [...byId.values()]
}

const pickPaper = ({ id, title, topics, embedding }: Signal) => ({ id, title, topics, embedding })
