import {
  addSignal, clearProfile, emptyProfile, loadProfile, markSeen, removeSignal, saveProfile, type SignalKind,
} from '../recommender'
import type { Paper, ReactionCounts, ReactionKind } from '../types'
import { api, problemOf } from './api'
import { device } from './device'
import { createEvents } from './events'
import { createSavedStore, createStore } from './store'
import { arxivUrl } from './text'

export type Prefs = {
  topics: string[]
  /** The topic picker was answered or skipped. */
  welcomed: boolean
  shareActivity: boolean
  captions: boolean
  dataSaver: boolean
}
export const prefs = createSavedStore<Prefs>('scrollxiv.prefs', 1, {
  topics: [], welcomed: false, shareActivity: true, captions: true, dataSaver: false,
})

export type SavedPaper = Paper & { saved_at: number }
type Waiting = { id: string; kind: ReactionKind; on: boolean }
type Library = { liked: string[]; requested: string[]; saved: SavedPaper[]; waiting: Waiting[] }
export const library = createSavedStore<Library>('scrollxiv.library', 1, { liked: [], requested: [], saved: [], waiting: [] })

export const profile = createStore(safeProfile(), (value) => {
  try {
    saveProfile(localStorage, value)
  } catch {
    // Storage is blocked. The feed still learns until the tab closes.
  }
})
function safeProfile() {
  try {
    return loadProfile(localStorage)
  } catch {
    return emptyProfile()
  }
}

/** Sound stays off until the first tap, then on for the rest of the visit. */
export const muted = createStore(true)

/** Newer like, save and request counts than the ones a feed was loaded with. */
export const counts = createStore<Record<string, ReactionCounts>>({})

/** Filled by the For You feed, so signals from other screens can carry the paper's embedding. */
export const embeddings = new Map<string, string>()

export const events = createEvents(() => prefs.get().shareActivity)

export type Toast = { id: number; text: string; action?: { label: string; run: () => void } }
export const toast = createStore<Toast | null>(null)
let toastId = 0
export const showToast = (text: string, action?: Toast['action']) => toast.set({ id: ++toastId, text, action })
window.addEventListener('scrollxiv:storage-full', () => showToast('This browser is out of space, so that was not kept'))

export function signal(paper: Paper, kind: SignalKind): void {
  profile.set((p) => addSignal(p, { ...paper, embedding: embeddings.get(paper.id) ?? null }, kind, Date.now()))
}
export const seen = (id: string) => profile.set((p) => markSeen(p, id))

export function resetFeed(): void {
  profile.set(emptyProfile())
  clearProfile(localStorage)
}

export const isLiked = (l: Library, id: string) => l.liked.includes(id)
export const isSaved = (l: Library, id: string) => l.saved.some((p) => p.id === id)
export const isRequested = (l: Library, id: string) => l.requested.includes(id)

const toggleId = (list: string[], id: string, on: boolean) => (on ? [...list.filter((x) => x !== id), id] : list.filter((x) => x !== id))

export function setLiked(paper: Paper, on: boolean): void {
  if (isLiked(library.get(), paper.id) === on) return
  library.set((l) => ({ ...l, liked: toggleId(l.liked, paper.id, on) }))
  if (on) signal(paper, 'like')
  else profile.set((p) => removeSignal(p, paper.id, 'like'))
  void react(paper, 'like', on)
}

export function setSaved(paper: Paper, on: boolean): void {
  if (isSaved(library.get(), paper.id) === on) return
  library.set((l) => ({
    ...l,
    saved: on ? [{ ...onlyPaper(paper), saved_at: Date.now() }, ...l.saved] : l.saved.filter((p) => p.id !== paper.id),
  }))
  if (on) signal(paper, 'save')
  else profile.set((p) => removeSignal(p, paper.id, 'save'))
  showToast(on ? 'Saved on this device' : 'Removed from Saved', on ? undefined : { label: 'Undo', run: () => setSaved(paper, true) })
  void react(paper, 'save', on)
}

export function requestVideo(paper: Paper): void {
  if (isRequested(library.get(), paper.id)) return
  library.set((l) => ({ ...l, requested: toggleId(l.requested, paper.id, true) }))
  showToast('Got it. The most wanted papers get a video first')
  void react(paper, 'request', true)
}

export function notInterested(paper: Paper): void {
  signal(paper, 'not_interested')
  events.add(paper.id, 'not_interested')
  showToast('Okay, fewer like this', {
    label: 'Undo',
    run: () => profile.set((p) => removeSignal(p, paper.id, 'not_interested')),
  })
}

export function openedPaper(paper: Paper): void {
  signal(paper, 'open_paper')
  events.add(paper.id, 'open_paper')
}

export async function share(paper: Paper): Promise<void> {
  const url = `${location.origin}/abs/${paper.id}`
  try {
    if (navigator.share) await navigator.share({ title: paper.title, url })
    else {
      await navigator.clipboard.writeText(url)
      showToast('Link copied')
    }
    events.add(paper.id, 'share')
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') return
    showToast(`Copy this link: ${arxivUrl(paper)}`)
  }
}

const FIELD: Record<ReactionKind, keyof ReactionCounts> = { like: 'likes', save: 'saves', request: 'requests' }

export const countsFor = (all: Record<string, ReactionCounts>, paper: Paper): ReactionCounts =>
  all[paper.id] ?? { likes: paper.likes, saves: paper.saves, requests: paper.requests }

/** Shows the new count at once and corrects it when the server answers. Without a connection it waits. */
async function react(paper: Paper, kind: ReactionKind, on: boolean): Promise<void> {
  counts.set((all) => {
    const now = countsFor(all, paper)
    return { ...all, [paper.id]: { ...now, [FIELD[kind]]: Math.max(0, now[FIELD[kind]] + (on ? 1 : -1)) } }
  })
  library.set((l) => ({ ...l, waiting: [...l.waiting.filter((w) => w.id !== paper.id || w.kind !== kind), { id: paper.id, kind, on }] }))
  await sendWaiting()
}

let sending = false
export async function sendWaiting(): Promise<void> {
  if (sending) return
  sending = true
  try {
    for (;;) {
      const next = library.get().waiting[0]
      if (!next) return
      try {
        const updated = await api.react(next.id, device(), next.kind, next.on)
        // A newer tap may be waiting. Its own answer will follow.
        const newer = library.get().waiting.some((w) => w !== next && w.id === next.id)
        if (!newer && library.get().waiting.includes(next)) counts.set((all) => ({ ...all, [next.id]: updated }))
      } catch (error) {
        if (['offline', 'busy'].includes(problemOf(error))) return // try again later
      }
      library.set((l) => ({ ...l, waiting: l.waiting.filter((w) => w !== next) }))
    }
  } finally {
    sending = false
  }
}

function onlyPaper(p: Paper): Paper {
  const { id, title, authors, summary, topics, code_url, published_at, featured_at, votes, comments, stars, stars_gained, likes, saves, requests, hot, reason, video } = p
  return { id, title, authors, summary, topics, code_url, published_at, featured_at, votes, comments, stars, stars_gained, likes, saves, requests, hot, reason, video }
}
