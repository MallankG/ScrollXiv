import type { Candidate } from '../types'
import type { Profile } from './profile'
import { scoreAll, WEIGHTS, type Scored } from './score'
import { learnTaste, type Taste } from './taste'

export const SURPRISE_EVERY = 8
export const CARD_EVERY = 3
export const MAX_SAME_TOPIC = 2
/** A video beats a card unless the card fits the viewer this much better. */
const VIDEO_HEAD_START = 0.25

export type FeedItem = { paper: Candidate; surprise: boolean; scored: Scored }

export type FeedInput = {
  candidates: Candidate[]
  profile: Profile
  followed: string[]
  now: number
  limit: number
  /** Items already placed before the new ones. They set the rhythm and are never repeated. */
  before?: FeedItem[]
}

export function buildFeed({ candidates, profile, followed, now, limit, before = [] }: FeedInput): FeedItem[] {
  const taste = learnTaste(candidates, profile, followed, now)
  const used = new Set([...profile.seen, ...before.map((b) => b.paper.id)])
  const pool: Scored[] = []
  for (const scored of scoreAll(candidates, taste, now)) {
    if (used.has(scored.item.id)) continue
    used.add(scored.item.id) // also removes duplicates inside the candidate file
    pool.push(scored)
  }
  pool.sort((a, b) => b.total - a.total || a.item.id.localeCompare(b.item.id))

  const out = [...before]
  while (out.length < before.length + limit && pool.length) {
    const place = out.length + 1
    const blocked = topicToAvoid(out)
    const allowed = pool.filter((s) => blocked === null || s.item.topics[0] !== blocked)
    const choices = allowed.length ? allowed : pool // only one topic is left
    const surprise = place % SURPRISE_EVERY === 0 ? pickSurprise(choices, taste) : null
    const next = surprise ?? pickNext(choices, place % CARD_EVERY === 0)
    pool.splice(pool.indexOf(next), 1)
    out.push({ paper: next.item, surprise: surprise !== null, scored: next })
  }
  return out.slice(before.length)
}

/** Ranks everything after the item on screen again. `keep` more items stay, because they are already loaded. */
export function rerankUpcoming(
  current: FeedItem[],
  index: number,
  input: Omit<FeedInput, 'before' | 'limit'>,
  keep = 1,
): FeedItem[] {
  const fixed = current.slice(0, index + 1 + keep)
  return [...fixed, ...buildFeed({ ...input, before: fixed, limit: Math.max(0, current.length - fixed.length) })]
}

function topicToAvoid(items: FeedItem[]): string | null {
  const last = items.slice(-MAX_SAME_TOPIC).map((i) => i.paper.topics[0])
  const topic = last[0]
  return topic !== undefined && last.length === MAX_SAME_TOPIC && last.every((t) => t === topic) ? topic : null
}

function pickNext(sorted: Scored[], cardTurn: boolean): Scored {
  const best = sorted[0]!
  const video = sorted.find((s) => s.item.video)
  if (cardTurn) return sorted.find((s) => !s.item.video) ?? best
  return video && video.total >= best.total - VIDEO_HEAD_START ? video : best
}

/** Something good from a topic the viewer has shown no interest in, and has not turned down either. */
function pickSurprise(sorted: Scored[], taste: Taste): Scored | null {
  if (taste.topics.size === 0) return null // nothing is "usual" yet
  const outside = sorted.filter((s) => s.item.topics.length > 0 && s.parts.penalty < 0.1 && !s.item.topics.some((t) => taste.topics.has(t)))
  const appeal = ({ parts }: Scored) =>
    WEIGHTS.popularity * parts.popularity + WEIGHTS.freshness * parts.freshness + WEIGHTS.quality * parts.quality
  return outside.reduce<Scored | null>((best, s) => (!best || appeal(s) > appeal(best) ? s : best), null)
}
