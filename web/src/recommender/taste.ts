import type { Candidate } from '../types'
import { weighPapers, type PaperWeight, type Profile, type SignalKind } from './profile'
import { center, decodeEmbedding, dot, normalize, weightedMean, type Vector } from './vectors'

export const MAX_GROUPS = 5
/** Picking a topic counts about as much as liking one paper about it. */
const FOLLOW_POINTS = 2
/** With fewer vectors than this their average says nothing useful. */
const MIN_FOR_CENTERING = 12

export type Member = { title: string; kind: SignalKind; vector: Vector | null; /** Before centering. */ original: Vector | null; topics: string[] }
export type Group = { center: Vector | null; topic: string | null; weight: number; members: Member[] }
export type Rejection = { vector: Vector | null; topics: string[]; strength: number }

export type Taste = {
  groups: Group[]
  /** Interest in each topic, 0 to 1. */
  topics: Map<string, number>
  followed: Set<string>
  rejections: Rejection[]
  mean: Vector | null
  /** Two papers more alike than this are about the same thing. */
  alike: number
}

const decoded = new WeakMap<Candidate, Vector | null>()

export function vectorOf(candidate: Candidate): Vector | null {
  let v = decoded.get(candidate)
  if (v === undefined) {
    v = decodeEmbedding(candidate.embedding)
    decoded.set(candidate, v)
  }
  return v
}

/** Works out up to five separate interests, so liking robotics and biology is not averaged into neither. */
export function learnTaste(candidates: Candidate[], profile: Profile, followedTopics: string[], now: number): Taste {
  const vectors = candidates.map(vectorOf).filter((v): v is Vector => v !== null)
  const mean = vectors.length >= MIN_FOR_CENTERING ? scaled(weightedMean(vectors)!, 1 / vectors.length) : null
  const centered = (v: Vector | null) => v && center(v, mean)
  const alike = typicalSimilarity(vectors.map((v) => centered(v)).filter((v): v is Vector => v !== null))

  const papers = weighPapers(profile, now)
  const followed = new Set(followedTopics)

  const seeds = [...followed].map((topic) => {
    const own = candidates.filter((c) => c.topics[0] === topic).map((c) => centered(vectorOf(c)))
    const present = own.filter((v): v is Vector => v !== null)
    const sum = weightedMean(present)
    return { topic, weight: FOLLOW_POINTS, vector: sum && normalize(sum), member: null }
  })
  const liked = papers
    .filter((p) => p.weight > 0)
    .map((p) => {
      const original = decodeEmbedding(p.embedding)
      const vector = centered(original)
      const member: Member = { title: p.title, kind: p.kind, vector, original, topics: p.topics }
      return { topic: p.topics[0] ?? null, weight: p.weight, vector, member }
    })

  return {
    groups: groupInterests([...liked, ...seeds], alike),
    topics: topicInterest(papers, followed),
    followed,
    rejections: papers
      .filter((p) => p.weight < 0)
      .map((p) => ({
        vector: centered(decodeEmbedding(p.embedding)),
        topics: p.topics,
        strength: Math.min(1, -p.weight / 4),
      })),
    mean,
    alike,
  }
}

type Point = { topic: string | null; weight: number; vector: Vector | null; member: Member | null }

function groupInterests(points: Point[], alike: number): Group[] {
  const groups: Group[] = []
  const closeness = (p: Point, g: Group) => {
    if (p.vector && g.center) return dot(p.vector, g.center)
    return p.topic !== null && p.topic === g.topic ? 1 : -1
  }
  for (const point of [...points].sort((a, b) => b.weight - a.weight)) {
    let best: Group | null = null
    let bestCloseness = -Infinity
    for (const group of groups) {
      const c = closeness(point, group)
      if (c > bestCloseness) [best, bestCloseness] = [group, c]
    }
    if (best && bestCloseness >= alike) {
      if (point.vector && best.center) {
        best.center = normalize(weightedMean([best.center, point.vector], [best.weight, point.weight])!) ?? best.center
      }
      best.center ??= point.vector
      best.weight += point.weight
      if (point.member) best.members.push(point.member)
    } else if (groups.length < MAX_GROUPS) {
      groups.push({
        center: point.vector,
        topic: point.topic,
        weight: point.weight,
        members: point.member ? [point.member] : [],
      })
    }
  }
  return groups
}

function topicInterest(papers: PaperWeight[], followed: Set<string>): Map<string, number> {
  const raw = new Map<string, number>()
  const add = (topic: string, points: number) => raw.set(topic, (raw.get(topic) ?? 0) + points)
  for (const topic of followed) add(topic, FOLLOW_POINTS)
  for (const paper of papers) paper.topics.forEach((t, i) => add(t, i === 0 ? paper.weight : paper.weight / 2))
  const max = Math.max(1, ...raw.values())
  const out = new Map<string, number>()
  // The square root keeps a second interest visible next to a very strong first one.
  for (const [topic, points] of raw) if (points > 0) out.set(topic, Math.sqrt(points / max))
  return out
}

/** Average similarity plus one standard deviation, from a sample of pairs. */
function typicalSimilarity(vectors: Vector[]): number {
  const step = Math.max(1, Math.floor(vectors.length / 50))
  const sample = vectors.filter((_, i) => i % step === 0)
  const values: number[] = []
  for (let i = 0; i < sample.length; i++) for (let j = i + 1; j < sample.length; j++) values.push(dot(sample[i]!, sample[j]!))
  if (values.length < 3) return 0.5
  const average = values.reduce((a, b) => a + b, 0) / values.length
  const spread = Math.sqrt(values.reduce((a, b) => a + (b - average) ** 2, 0) / values.length)
  return Math.min(0.9, Math.max(0.1, average + spread))
}

const scaled = (v: Vector, by: number) => v.map((x) => x * by)
