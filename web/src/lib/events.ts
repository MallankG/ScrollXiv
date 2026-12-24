import type { EventKind } from '../types'
import { api, problemOf } from './api'
import { device } from './device'

type Event = { paper_id: string; kind: EventKind; seconds?: number }

const SEND_AT = 25
const MAX_PER_REQUEST = 50
const MAX_WAITING = 200
const EVERY_MS = 30_000

/** Collects usage events and sends them in batches, because every request counts toward the free limit. */
export class EventQueue {
  private waiting: Event[] = []
  private timer: ReturnType<typeof setTimeout> | null = null
  private readonly send: (events: Event[]) => Promise<unknown>
  private readonly allowed: () => boolean

  constructor(send: (events: Event[]) => Promise<unknown>, allowed: () => boolean) {
    this.send = send
    this.allowed = allowed
  }

  add(paper_id: string, kind: EventKind, seconds?: number): void {
    if (!this.allowed()) return
    this.waiting.push(seconds === undefined ? { paper_id, kind } : { paper_id, kind, seconds: Math.round(seconds * 10) / 10 })
    this.waiting = this.waiting.slice(-MAX_WAITING)
    if (this.waiting.length >= SEND_AT) void this.flush()
    else this.timer ??= setTimeout(() => void this.flush(), EVERY_MS)
  }

  async flush(): Promise<void> {
    if (this.timer) clearTimeout(this.timer)
    this.timer = null
    if (!this.allowed()) this.waiting = []
    const batch = this.waiting.splice(0, MAX_PER_REQUEST)
    if (!batch.length) return
    try {
      await this.send(batch)
    } catch (error) {
      // Try again with the next batch, unless the server says the data itself is wrong.
      if (['offline', 'busy', 'failed'].includes(problemOf(error))) this.waiting = [...batch, ...this.waiting].slice(-MAX_WAITING)
    }
  }
}

export const createEvents = (allowed: () => boolean) => {
  const queue = new EventQueue((events) => api.events(device(), events), allowed)
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') void queue.flush()
  })
  return queue
}
