import type { Candidate } from '../types'
import { api, problemOf, type Problem } from '../lib/api'
import { embeddings, prefs, profile } from '../lib/state'
import { createStore } from '../lib/store'
import { buildFeed, explain, rerankUpcoming, type Explanation, type FeedItem } from '../recommender'
import { topicLabel } from '../lib/topics'

const BATCH = 24
const REFRESH_MS = 30 * 60_000

type ForYou = {
  status: 'idle' | 'loading' | 'ready' | 'problem'
  problem: Problem | null
  items: FeedItem[]
  index: number
}
const start: ForYou = { status: 'idle', problem: null, items: [], index: 0 }
export const forYou = createStore<ForYou>(start)

let candidates: Candidate[] = []
let loadedAt = 0
let rankedFor: unknown[] = []

const input = () => ({ candidates, profile: profile.get(), followed: prefs.get().topics, now: Date.now() })
const taste = () => [profile.get().signals, prefs.get().topics]

export async function loadForYou(): Promise<void> {
  const { status, items } = forYou.get()
  if (status === 'loading') return
  if (status === 'ready' && items.length && Date.now() - loadedAt < REFRESH_MS) {
    rerank()
    return
  }
  forYou.set((s) => ({ ...s, status: items.length ? 'ready' : 'loading', problem: null }))
  try {
    const file = await api.candidates()
    candidates = file.items
    loadedAt = Date.now()
    embeddings.clear()
    for (const c of candidates) if (c.embedding) embeddings.set(c.id, c.embedding)
    rankedFor = taste()
    forYou.set((s) => ({
      ...s,
      status: 'ready',
      items: s.items.length ? rerankUpcoming(s.items, s.index, input()) : buildFeed({ ...input(), limit: BATCH }),
    }))
  } catch (error) {
    if (!items.length) forYou.set((s) => ({ ...s, status: 'problem', problem: problemOf(error) }))
  }
}

export function extendForYou(): void {
  forYou.set((s) => {
    const more = s.status === 'ready' ? buildFeed({ ...input(), before: s.items, limit: BATCH }) : []
    return more.length ? { ...s, items: [...s.items, ...more] } : s
  })
}

export const showForYou = (index: number) => forYou.set((s) => ({ ...s, index }))

/** Ranks what comes next again, when the viewer's taste changed. The item on screen never moves. */
export function rerank(): void {
  const now = taste()
  if (forYou.get().status !== 'ready' || now.every((part, i) => part === rankedFor[i])) return
  rankedFor = now
  forYou.set((s) => {
    const onScreen = s.items[s.index]?.paper.id
    const last = profile.get().signals.at(-1)
    // After "not interested" even the loaded next item may be wrong. Otherwise keep it, so the swipe stays smooth.
    const keep = last?.kind === 'not_interested' && last.id === onScreen ? 0 : 1
    return { ...s, items: rerankUpcoming(s.items, s.index, input(), keep) }
  })
}

export function restartForYou(): void {
  forYou.set(start)
  loadedAt = 0
}

const explained = new WeakMap<FeedItem, Explanation>()
export function whyShown(item: FeedItem): Explanation {
  let why = explained.get(item)
  if (!why) explained.set(item, (why = explain(item, topicLabel)))
  return why
}
