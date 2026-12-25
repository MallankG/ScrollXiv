import type { Candidate } from '../types'
import { buildFeed } from './feed'
import { addSignal, emptyProfile, markSeen, POINTS, type SignalKind } from './profile'

export type Session = { followed: string[]; events: { id: string; kind: SignalKind; at: number }[] }
export type Metrics = {
  /** Share of later liked papers found in the first 10. */
  hitsAt10: number
  /** Average of 1 / place of each later liked paper. */
  reciprocalRank: number
}
export type Replay = { viewers: number; recommender: Metrics; popularity: Metrics }

/**
 * Replays old sessions: learn from the first part of each, then check how high the papers
 * the viewer liked afterwards would have ranked, next to a plain "most popular" list.
 */
export function replay(sessions: Session[], candidates: Candidate[], learnShare = 0.5): Replay {
  const byId = new Map(candidates.map((c) => [c.id, c]))
  const popular = [...candidates].sort((a, b) => b.hot - a.hot)
  const ours: number[] = []
  const theirs: number[] = []
  let viewers = 0

  for (const session of sessions) {
    const events = [...session.events].filter((e) => byId.has(e.id)).sort((a, b) => a.at - b.at)
    const split = Math.floor(events.length * learnShare)
    let profile = emptyProfile()
    for (const event of events.slice(0, split)) {
      profile = markSeen(addSignal(profile, byId.get(event.id)!, event.kind, event.at), event.id)
    }
    const seen = new Set(profile.seen)
    const later = new Set(events.slice(split).filter((e) => POINTS[e.kind] > 0 && !seen.has(e.id)).map((e) => e.id))
    if (!later.size) continue
    viewers++
    const now = events[split]!.at
    const feed = buildFeed({ candidates, profile, followed: session.followed, now, limit: candidates.length })
    const place = (ids: string[], id: string) => ids.indexOf(id) + 1
    const feedIds = feed.map((f) => f.paper.id)
    const popularIds = popular.map((c) => c.id).filter((id) => !seen.has(id))
    for (const id of later) {
      ours.push(place(feedIds, id))
      theirs.push(place(popularIds, id))
    }
  }
  return { viewers, recommender: summarize(ours), popularity: summarize(theirs) }
}

function summarize(places: number[]): Metrics {
  const n = places.length || 1
  return {
    hitsAt10: places.filter((p) => p > 0 && p <= 10).length / n,
    reciprocalRank: places.reduce((sum, p) => sum + (p > 0 ? 1 / p : 0), 0) / n,
  }
}
