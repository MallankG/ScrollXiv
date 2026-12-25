import { createStore } from '../lib/store'

/** What the video on screen is doing. The details panel and keyboard shortcuts use this. */
export type Playback = { paperId: string; time: number }
export const playback = createStore<Playback | null>(null)

export type Player = { toggle: () => void; toggleSound: () => void; seek: (seconds: number) => void }
export const player: { current: Player | null } = { current: null }
