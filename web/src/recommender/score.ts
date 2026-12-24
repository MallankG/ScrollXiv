import type { Candidate } from '../types'
import { freshDate } from '../lib/text'
import { vectorOf, type Group, type Member, type Taste } from './taste'
import { center, dot, type Vector } from './vectors'

export const WEIGHTS = { match: 0.45, popularity: 0.2, freshness: 0.15, quality: 0.1, followed: 0.1 }
/** Unrelated papers already score about 0.75, so nothing below this is called similar. */
export const SIMILAR_FROM = 0.8
const REJECTION = 0.5
const FRESH_HALF_LIFE_DAYS = 5
const DAY = 86_400_000

export type Parts = Record<keyof typeof WEIGHTS, number> & { penalty: number }
export type Scored = {
  item: Candidate
  total: number
  parts: Parts
  /** The liked paper closest to this one. */
  like: Member | null
  /** The topic the viewer follows, if this paper has one. */
  followed: string | undefined
}

/** Scores every candidate. Each part is put on a 0 to 1 scale before the weights are applied. */
export function scoreAll(candidates: Candidate[], taste: Taste, now: number): Scored[] {
  const vectors = candidates.map((c) => {
    const v = vectorOf(c)
    return v && center(v, taste.mean)
  })
  const closest = vectors.map((v) => closestGroup(v, taste.groups))
  const similarity = minMax(closest.map((c) => c?.value ?? null))
  const popularity = percentiles(candidates.map((c) => finite(c.hot)))

  return candidates.map((item, i) => {
    const byTopic = topicMatch(item, taste)
    const bySimilarity = similarity[i]
    const followed = item.topics.find((t) => taste.followed.has(t))
    const parts: Parts = {
      match: bySimilarity == null ? byTopic : 0.6 * bySimilarity + 0.4 * byTopic,
      popularity: popularity[i]!,
      freshness: freshness(freshDate(item), now),
      quality: clamp(finite(item.quality)),
      followed: followed === undefined ? 0 : 1,
      penalty: rejectionPenalty(item, vectors[i] ?? null, taste),
    }
    let total = -parts.penalty
    for (const key of Object.keys(WEIGHTS) as (keyof typeof WEIGHTS)[]) total += WEIGHTS[key] * parts[key]
    return { item, total, parts, followed, like: closestMember(item, vectors[i] ?? null, taste, closest[i]?.group ?? null) }
  })
}

function closestGroup(v: Vector | null, groups: Group[]): { group: Group; value: number } | null {
  if (!v) return null
  const strongest = Math.max(...groups.map((g) => g.weight))
  let best: { group: Group; value: number } | null = null
  for (const group of groups) {
    if (!group.center) continue
    const value = dot(v, group.center) * (0.7 + (0.3 * group.weight) / strongest)
    if (!best || value > best.value) best = { group, value }
  }
  return best
}

function closestMember(item: Candidate, v: Vector | null, taste: Taste, group: Group | null): Member | null {
  let best: Member | null = null
  let bestValue = taste.alike
  const original = vectorOf(item)
  if (v && group) {
    for (const member of group.members) {
      if (!original || !member.original || dot(original, member.original) < SIMILAR_FROM) continue
      const value = member.vector ? dot(v, member.vector) : -1
      if (value >= bestValue) [best, bestValue] = [member, value]
    }
    if (best) return best
  }
  if (v) return null
  const main = item.topics[0]
  return taste.groups.flatMap((g) => g.members).find((m) => main !== undefined && m.topics[0] === main) ?? null
}

export function topicMatch(item: Candidate, taste: Taste): number {
  return Math.max(0, ...item.topics.map((t, i) => (taste.topics.get(t) ?? 0) * (i === 0 ? 1 : 0.7)))
}

function rejectionPenalty(item: Candidate, v: Vector | null, taste: Taste): number {
  let worst = 0
  for (const rejected of taste.rejections) {
    const likeness =
      v && rejected.vector
        ? clamp((dot(v, rejected.vector) - taste.alike) / (1 - taste.alike))
        : 0.6 * overlap(item.topics, rejected.topics)
    worst = Math.max(worst, likeness * rejected.strength)
  }
  return REJECTION * worst
}

function overlap(a: string[], b: string[]): number {
  const shared = a.filter((t) => b.includes(t)).length
  return shared === 0 ? 0 : shared / new Set([...a, ...b]).size
}

export function freshness(date: string, now: number): number {
  const time = Date.parse(date)
  if (Number.isNaN(time)) return 0
  return 0.5 ** (Math.max(0, now - time) / DAY / FRESH_HALF_LIFE_DAYS)
}

function minMax(values: (number | null)[]): (number | null)[] {
  const present = values.filter((v): v is number => v !== null)
  const low = Math.min(...present)
  const range = Math.max(...present) - low
  return values.map((v) => (v === null ? null : range > 1e-9 ? (v - low) / range : 0.5))
}

/** Share of papers this one beats, with ties sharing a place. One viral paper then can not flatten the rest. */
export function percentiles(values: number[]): number[] {
  if (values.length < 2) return values.map(() => 0.5)
  const sorted = [...values].sort((a, b) => a - b)
  const place = new Map<number, number>()
  for (let i = 0; i < sorted.length; ) {
    let end = i
    while (end + 1 < sorted.length && sorted[end + 1] === sorted[i]) end++
    place.set(sorted[i]!, (i + end) / 2 / (sorted.length - 1))
    i = end + 1
  }
  return values.map((v) => place.get(v)!)
}

const finite = (n: number) => (Number.isFinite(n) ? n : 0)
const clamp = (n: number) => Math.min(1, Math.max(0, n))
