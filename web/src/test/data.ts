import type { Candidate, Paper, PaperDetail, Video } from '../types'

export const NOW = Date.parse('2026-12-24T12:00:00Z')

export function random(seed: number): () => number {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 2 ** 32
  }
}

export function encode(vector: number[]): string {
  const length = Math.sqrt(vector.reduce((a, b) => a + b * b, 0))
  const max = Math.max(...vector.map((x) => Math.abs(x / length)))
  return btoa(vector.map((x) => String.fromCharCode(Math.round((x / length / max) * 127) & 255)).join(''))
}

export const video = (id: string, over: Partial<Video> = {}): Video => ({
  id: `v-${id}`,
  url: `/media/${id}.mp4`,
  thumbnail: `/media/${id}.jpg`,
  captions: `/media/${id}.vtt`,
  title: `Video about ${id}`,
  takeaway: 'One thing to remember.',
  duration: 60,
  width: 1080,
  height: 1920,
  published_at: '2026-12-24T00:00:00Z',
  ...over,
})

export const paper = (id: string, over: Partial<Paper> = {}): Paper => ({
  id,
  title: `Paper ${id}`,
  authors: ['Ada Lovelace', 'Alan Turing'],
  summary: 'A short plain summary.',
  topics: ['language-models'],
  code_url: null,
  published_at: '2026-12-23T12:00:00Z',
  featured_at: null,
  votes: 12,
  comments: 1,
  stars: 0,
  stars_gained: 0,
  likes: 3,
  saves: 2,
  requests: 0,
  hot: 1,
  reason: '12 votes',
  video: null,
  ...over,
})

export const candidate = (id: string, over: Partial<Candidate> = {}): Candidate => ({
  ...paper(id),
  embedding: null,
  quality: 0.5,
  ...over,
})

export const detail = (id: string, over: Partial<PaperDetail> = {}): PaperDetail => ({
  ...paper(id),
  abstract: `Abstract of ${id}.`,
  license: null,
  arxiv_url: `https://arxiv.org/abs/${id}`,
  timeline: [],
  similar: [],
  ...over,
})

export const TOPICS = [
  'language-models', 'reasoning', 'agents', 'vision', 'generative-media', '3d', 'robotics',
  'reinforcement-learning', 'audio', 'efficiency', 'safety', 'evaluation', 'science', 'theory',
]

/**
 * A made-up library shaped like the real one: all embeddings share a large common part,
 * so papers on different topics still score about 0.8 against each other.
 */
export function library({ size = 280, videoEvery = 4, embeddings = true, seed = 7 } = {}): Candidate[] {
  const rnd = random(seed)
  const gauss = () => Math.sqrt(-2 * Math.log(1 - rnd())) * Math.cos(2 * Math.PI * rnd())
  const direction = () => Array.from({ length: 384 }, gauss)
  const common = direction()
  const centers = new Map(TOPICS.map((t) => [t, direction()]))
  return Array.from({ length: size }, (_, i) => {
    const topic = TOPICS[i % TOPICS.length]!
    const own = centers.get(topic)!
    const vector = common.map((c, j) => 2 * c + 0.7 * own[j]! + 0.6 * gauss())
    const id = `2612.${String(i + 1).padStart(5, '0')}`
    return candidate(id, {
      topics: [topic],
      embedding: embeddings ? encode(vector) : null,
      quality: rnd(),
      hot: Math.exp(gauss()),
      published_at: new Date(NOW - rnd() * 20 * 86_400_000).toISOString(),
      // The step avoids giving every video to the same few topics.
      video: Math.floor(i * 7.3) % videoEvery === 0 ? video(id) : null,
    })
  })
}
