import { describe, expect, it } from 'vitest'
import type { Candidate } from '../types'
import { candidate, encode, library, NOW, random, TOPICS, video } from '../test/data'
import { CARD_EVERY, MAX_SAME_TOPIC, SURPRISE_EVERY } from './feed'
import {
  addSignal, buildFeed, clearProfile, emptyProfile, explain, loadProfile, markSeen, removeSignal,
  replay, rerankUpcoming, saveProfile, type FeedItem, type Profile, type Session, type SignalKind,
} from './index'
import { decayedPoints, HALF_LIFE_DAYS, POINTS, weighPapers } from './profile'
import { freshness, percentiles, scoreAll, WEIGHTS } from './score'
import { learnTaste, MAX_GROUPS } from './taste'
import { decodeEmbedding, dot } from './vectors'

const DAY = 86_400_000
const ids = (feed: FeedItem[]) => feed.map((f) => f.paper.id)
const topicsOf = (feed: FeedItem[]) => feed.map((f) => f.paper.topics[0])

function act(profile: Profile, papers: Candidate[], kind: SignalKind, at = NOW - DAY): Profile {
  return papers.reduce((p, c) => markSeen(addSignal(p, c, kind, at), c.id), profile)
}
const about = (all: Candidate[], topic: string, n: number) => all.filter((c) => c.topics[0] === topic).slice(0, n)

function longestRun(topics: (string | undefined)[]): number {
  let longest = 0
  let run = 0
  topics.forEach((t, i) => {
    run = i > 0 && t === topics[i - 1] ? run + 1 : 1
    longest = Math.max(longest, run)
  })
  return longest
}

describe('signals', () => {
  it('uses the points from the contract', () => {
    expect(POINTS).toEqual({ save: 3, finish: 3, like: 2, open_paper: 2, half: 1, skip: -1, not_interested: -4 })
  })

  it('halves points every 14 days', () => {
    const at = (days: number) =>
      decayedPoints({ id: 'a', kind: 'save', at: NOW - days * DAY, title: '', topics: [], embedding: null }, NOW)
    expect(HALF_LIFE_DAYS).toBe(14)
    expect(at(0)).toBe(3)
    expect(at(14)).toBeCloseTo(1.5)
    expect(at(28)).toBeCloseTo(0.75)
    expect(at(-1)).toBe(3) // a clock set back must not inflate points
  })

  it('counts an action once per paper and lets finishing replace half watched', () => {
    const a = candidate('a')
    let p = addSignal(emptyProfile(), a, 'half', NOW)
    p = addSignal(p, a, 'finish', NOW)
    p = addSignal(p, a, 'finish', NOW)
    p = addSignal(p, a, 'half', NOW)
    p = addSignal(p, a, 'like', NOW)
    expect(p.signals.map((s) => s.kind)).toEqual(['finish', 'like'])
    expect(weighPapers(p, NOW)[0]).toMatchObject({ weight: 5, kind: 'finish' })
    expect(removeSignal(p, 'a', 'like').signals.map((s) => s.kind)).toEqual(['finish'])
  })

  it('keeps the stored history bounded', () => {
    let p = emptyProfile()
    for (let i = 0; i < 450; i++) p = addSignal(p, candidate(`p${i}`), 'skip', NOW)
    expect(p.signals).toHaveLength(400)
    expect(p.signals.at(-1)!.id).toBe('p449')
  })
})

describe('embeddings', () => {
  it('reads signed bytes into a unit vector', () => {
    const v = decodeEmbedding(encode([3, -4]))!
    expect(v[0]).toBeCloseTo(0.6, 1)
    expect(v[1]).toBeCloseTo(-0.8, 1)
    expect(dot(v, v)).toBeCloseTo(1) // so a dot product is the similarity
  })
  it('returns null for missing or broken data', () => {
    for (const bad of [null, undefined, '', '***', btoa('\0\0\0')]) expect(decodeEmbedding(bad)).toBeNull()
  })
  it('the test library bunches up like the real model does', () => {
    const [a, b] = library().map((c) => decodeEmbedding(c.embedding)!)
    expect(dot(a!, b!)).toBeGreaterThan(0.7)
  })
})

describe('taste', () => {
  it('keeps separate interests apart, up to five', () => {
    const all = library()
    const liked = ['robotics', 'science', 'audio'].flatMap((t) => about(all, t, 3))
    const taste = learnTaste(all, act(emptyProfile(), liked, 'like'), [], NOW)
    expect(taste.groups).toHaveLength(3)
    expect(new Set(taste.groups.map((g) => g.topic))).toEqual(new Set(['robotics', 'science', 'audio']))

    const everything = TOPICS.flatMap((t) => about(all, t, 1))
    expect(learnTaste(all, act(emptyProfile(), everything, 'like'), TOPICS, NOW).groups).toHaveLength(MAX_GROUPS)
  })

  it('groups by topic when there are no embeddings', () => {
    const all = library({ embeddings: false })
    const liked = [...about(all, 'vision', 2), ...about(all, 'theory', 2)]
    expect(learnTaste(all, act(emptyProfile(), liked, 'save'), [], NOW).groups).toHaveLength(2)
  })
})

describe('score', () => {
  it('weighs the parts as the contract says and keeps each between 0 and 1', () => {
    expect(WEIGHTS).toEqual({ match: 0.45, popularity: 0.2, freshness: 0.15, quality: 0.1, followed: 0.1 })
    const all = library()
    const profile = act(act(emptyProfile(), about(all, 'vision', 3), 'save'), about(all, 'audio', 1), 'not_interested')
    for (const s of scoreAll(all, learnTaste(all, profile, ['vision'], NOW), NOW)) {
      for (const part of Object.values(s.parts)) {
        expect(part).toBeGreaterThanOrEqual(0)
        expect(part).toBeLessThanOrEqual(1)
      }
      const p = s.parts
      expect(s.total).toBeCloseTo(
        0.45 * p.match + 0.2 * p.popularity + 0.15 * p.freshness + 0.1 * p.quality + 0.1 * p.followed - p.penalty,
      )
    }
  })

  it('spreads bunched-up similarities over the whole scale', () => {
    const all = library()
    const profile = act(emptyProfile(), about(all, 'robotics', 3), 'like')
    const match = scoreAll(all, learnTaste(all, profile, [], NOW), NOW).map((s) => s.parts.match)
    expect(Math.max(...match) - Math.min(...match)).toBeGreaterThan(0.8)
  })

  it('lowers papers like one the viewer turned down, more than like one they skipped', () => {
    const all = library()
    const [bad] = about(all, 'safety', 1)
    const penalty = (kind: SignalKind) => {
      const scored = scoreAll(all, learnTaste(all, act(emptyProfile(), [bad!], kind, NOW), [], NOW), NOW)
      const mean = (topic: string) => {
        const list = scored.filter((s) => s.item.topics[0] === topic && s.item.id !== bad!.id)
        return list.reduce((sum, s) => sum + s.parts.penalty, 0) / list.length
      }
      return { safety: mean('safety'), vision: mean('vision') }
    }
    expect(penalty('not_interested').safety).toBeGreaterThan(0.05)
    expect(penalty('not_interested').vision).toBeLessThan(0.01)
    expect(penalty('skip').safety).toBeLessThan(penalty('not_interested').safety)
  })

  it('counts a paper as fresh from the day it was featured', () => {
    const old = new Date(NOW - 20 * DAY).toISOString()
    const all = [
      candidate('old', { published_at: old }),
      candidate('featured', { published_at: old, featured_at: new Date(NOW).toISOString() }),
      candidate('featured-before', { published_at: new Date(NOW).toISOString(), featured_at: old }),
    ]
    const fresh = scoreAll(all, learnTaste(all, emptyProfile(), [], NOW), NOW).map((s) => s.parts.freshness)
    expect(fresh[0]).toBeLessThan(0.1)
    expect(fresh[1]).toBe(1)
    expect(fresh[2]).toBe(1)
  })

  it('survives bad dates and numbers', () => {
    const all = [candidate('a', { published_at: 'soon', hot: NaN, quality: Infinity }), candidate('b')]
    for (const s of scoreAll(all, learnTaste(all, emptyProfile(), [], NOW), NOW)) expect(s.total).not.toBeNaN()
    expect(freshness('soon', NOW)).toBe(0)
    expect(percentiles([5, 1, 1000, 1])).toEqual([2 / 3, 1 / 6, 1, 1 / 6])
  })
})

describe('feed rules', () => {
  const all = library()
  const profile = act(emptyProfile(), about(all, 'agents', 3), 'like')
  const feed = buildFeed({ candidates: all, profile, followed: ['agents', 'robotics'], now: NOW, limit: 60 })

  it('never repeats, and leaves out what was seen', () => {
    expect(feed).toHaveLength(60)
    expect(new Set(ids(feed)).size).toBe(60)
    for (const id of profile.seen) expect(ids(feed)).not.toContain(id)
    const twice = buildFeed({ candidates: [all[0]!, all[0]!], profile, followed: [], now: NOW, limit: 9 })
    expect(twice).toHaveLength(1)
  })

  it('shows at most two in a row from one topic', () => {
    expect(longestRun(topicsOf(feed))).toBeLessThanOrEqual(MAX_SAME_TOPIC)
  })

  it('still shows papers when only one topic is left', () => {
    const one = about(all, 'vision', 5)
    expect(buildFeed({ candidates: one, profile: emptyProfile(), followed: [], now: NOW, limit: 9 })).toHaveLength(5)
  })

  it('makes every eighth item a surprise from outside the usual topics', () => {
    feed.forEach((item, i) => {
      expect(item.surprise, `item ${i + 1}`).toBe((i + 1) % SURPRISE_EVERY === 0)
      if (item.surprise) expect(['agents', 'robotics']).not.toContain(item.paper.topics[0])
    })
  })

  it('makes every third item a card while videos last', () => {
    const videos = library({ videoEvery: 1 }).map((c, i) => (i % 2 ? { ...c, video: null } : c))
    const mixed = buildFeed({ candidates: videos, profile: emptyProfile(), followed: [], now: NOW, limit: 30 })
    mixed.forEach((item, i) => expect(item.paper.video === null, `item ${i + 1}`).toBe((i + 1) % CARD_EVERY === 0))
  })

  it('works with only cards, only videos, or nothing', () => {
    const input = { profile: emptyProfile(), followed: [], now: NOW, limit: 12 }
    const cards = all.map((c) => ({ ...c, video: null }))
    expect(buildFeed({ ...input, candidates: cards })).toHaveLength(12)
    expect(buildFeed({ ...input, candidates: cards.map((c) => ({ ...c, video: video(c.id) })) })).toHaveLength(12)
    expect(buildFeed({ ...input, candidates: [] })).toEqual([])
  })

  it('continues the rhythm when more items are added', () => {
    const input = { candidates: all, profile, followed: ['agents', 'robotics'], now: NOW }
    const first = buildFeed({ ...input, limit: 7 })
    const more = buildFeed({ ...input, limit: 33, before: first })
    expect(ids([...first, ...more])).toEqual(ids(feed.slice(0, 40)))
  })
})

describe('re-ranking after a signal', () => {
  const all = library()
  const input = { candidates: all, profile: emptyProfile(), followed: ['vision'], now: NOW }
  const feed = buildFeed({ ...input, limit: 30 })

  it('keeps everything up to the loaded next item in place and changes the rest', () => {
    const profile = act(emptyProfile(), about(all, 'science', 4), 'save')
    const next = rerankUpcoming(feed, 4, { ...input, profile })
    expect(ids(next).slice(0, 6)).toEqual(ids(feed).slice(0, 6))
    expect(next).toHaveLength(30)
    expect(new Set(ids(next)).size).toBe(30)
    const science = (f: FeedItem[]) => topicsOf(f).slice(6).filter((t) => t === 'science').length
    expect(science(next)).toBeGreaterThan(science(feed))
  })

  it('drops a turned-down topic from what comes next', () => {
    const profile = act(emptyProfile(), about(all, 'vision', 3), 'not_interested', NOW)
    const next = rerankUpcoming(feed, 0, { ...input, followed: [], profile }, 0)
    expect(next[0]).toBe(feed[0])
    expect(topicsOf(next).slice(1, 15)).not.toContain('vision')
  })
})

describe('five made-up viewers', () => {
  const viewers: { name: string; follows: string[]; likes: string[] }[] = [
    { name: 'robot builder', follows: ['robotics', 'vision', '3d'], likes: ['robotics', '3d'] },
    { name: 'chatbot engineer', follows: ['language-models', 'agents', 'efficiency'], likes: ['agents', 'language-models'] },
    { name: 'biologist', follows: ['science', 'evaluation', 'theory'], likes: ['science'] },
    { name: 'musician', follows: ['audio', 'generative-media', 'vision'], likes: ['audio', 'generative-media'] },
    { name: 'safety researcher', follows: ['safety', 'reasoning', 'reinforcement-learning'], likes: ['safety', 'reasoning'] },
  ]
  for (const embeddings of [true, false]) {
    for (const { name, follows, likes } of viewers) {
      it(`${name}, ${embeddings ? 'with' : 'without'} embeddings: 7 of the first 10 fit, no repeats`, () => {
        const all = library({ embeddings })
        const fits = new Set([...follows, ...likes])
        const check = (profile: Profile) => {
          const first = buildFeed({ candidates: all, profile, followed: follows, now: NOW, limit: 10 })
          expect(topicsOf(first).filter((t) => fits.has(t!)).length).toBeGreaterThanOrEqual(7)
          expect(new Set([...ids(first), ...profile.seen]).size).toBe(10 + profile.seen.length)
        }
        check(emptyProfile()) // right after picking topics
        let used = act(emptyProfile(), likes.flatMap((t) => about(all, t, 3)), 'like')
        used = act(used, about(all, TOPICS.find((t) => !fits.has(t))!, 2), 'not_interested')
        check(used)
      })
    }
  }

  it('beats a plain popularity list when old sessions are replayed', () => {
    const all = library()
    const rnd = random(3)
    const sessions: Session[] = viewers.map(({ follows, likes }) => ({
      followed: follows,
      events: likes
        .flatMap((t) => about(all, t, 12))
        .sort(() => rnd() - 0.5)
        .map((c, i) => ({ id: c.id, kind: i % 3 ? ('like' as const) : ('finish' as const), at: NOW - 10 * DAY + i * 60_000 })),
    }))
    const result = replay(sessions, all)
    expect(result.viewers).toBe(5)
    expect(result.recommender.hitsAt10).toBeGreaterThan(result.popularity.hitsAt10 * 1.5)
    expect(result.recommender.reciprocalRank).toBeGreaterThan(result.popularity.reciprocalRank * 1.5)
  })

  it('the replay skips sessions that teach nothing', () => {
    const all = library({ size: 20 })
    expect(replay([{ followed: [], events: [] }, { followed: [], events: [{ id: 'gone', kind: 'like', at: 1 }] }], all).viewers).toBe(0)
  })
})

describe('why am I seeing this', () => {
  const label = (id: string) => id.toUpperCase()

  it('names the liked paper it resembles', () => {
    const all = library()
    const liked = about(all, 'robotics', 1).map((c) => ({ ...c, title: 'Walking robots' }))
    const feed = buildFeed({ candidates: all, profile: act(emptyProfile(), liked, 'save'), followed: [], now: NOW, limit: 10 })
    const item = feed.find((f) => f.paper.topics[0] === 'robotics')!
    expect(explain(item, label).short).toBe('Similar to “Walking robots”, which you saved')
  })
  it('does not call papers similar below 0.80', () => {
    const liked = candidate('liked', { embedding: encode([1, 0, 0]) })
    const all = [candidate('near', { embedding: encode([0.9, 0.44, 0]) }), candidate('far', { embedding: encode([0.75, 0.66, 0]) })]
    const scored = scoreAll(all, learnTaste(all, act(emptyProfile(), [liked], 'like'), [], NOW), NOW)
    expect(scored.map((s) => s.like?.title)).toEqual(['Paper liked', undefined])
  })
  it('names the followed topic, and marks surprises', () => {
    const feed = buildFeed({ candidates: library(), profile: emptyProfile(), followed: ['vision'], now: NOW, limit: 8 })
    expect(explain(feed.find((f) => f.paper.topics[0] === 'vision')!, label).reasons).toContain('You follow VISION')
    expect(explain(feed[7]!, label).short).toBe('A surprise from outside your usual topics')
  })
  it('always has a reason', () => {
    const item = buildFeed({
      candidates: [candidate('x', { published_at: '2020-01-01T00:00:00Z', topics: [] })],
      profile: emptyProfile(), followed: [], now: NOW, limit: 1,
    })[0]!
    expect(explain(item, label).reasons).toEqual(['Added to keep your feed varied'])
  })
})

describe('storage', () => {
  it('survives a reload and can be reset', () => {
    const profile = act(emptyProfile(), [candidate('a')], 'like')
    expect(saveProfile(localStorage, profile)).toBe(true)
    expect(loadProfile(localStorage)).toEqual(profile)
    clearProfile(localStorage)
    expect(loadProfile(localStorage)).toEqual(emptyProfile())
  })
  it('starts fresh on another version or broken data', () => {
    for (const bad of ['{', 'null', '{"version":99,"signals":[],"seen":["a"]}', '{"version":1,"signals":{}}']) {
      localStorage.setItem('scrollxiv.profile', bad)
      expect(loadProfile(localStorage)).toEqual(emptyProfile())
    }
    localStorage.setItem('scrollxiv.profile', '{"version":1,"signals":[{"id":"a","kind":"toString","at":1,"title":"","topics":[],"embedding":null}],"seen":["a",4]}')
    expect(loadProfile(localStorage)).toEqual({ signals: [], seen: ['a'] })
  })
  it('keeps the newest half when space runs out, and says so when nothing fits', () => {
    const written: string[] = []
    const store = (limit: number) => ({
      getItem: () => null,
      removeItem() {},
      setItem: (_: string, value: string) => {
        if (value.length > limit) throw new DOMException('full', 'QuotaExceededError')
        written.push(value)
      },
    })
    const profile = { signals: [], seen: ['aaaa', 'bbbb'] }
    expect(saveProfile(store(42), profile)).toBe(true)
    expect(JSON.parse(written[0]!).seen).toEqual(['bbbb'])
    expect(saveProfile(store(1), profile)).toBe(false)
  })
})
