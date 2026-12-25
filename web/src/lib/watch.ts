import type { EventKind } from '../types'

/** Longer jumps between two time updates are seeks, not watching. */
const SEEK_JUMP = 1.5
export const SKIP_WITHIN_MS = 3000

/** Decides when a video counts as started, half watched and finished. Skipping ahead does not count as watching. */
export class WatchTracker {
  watched = 0
  private last: number | null = null
  private readonly sent = new Set<EventKind>()

  /** Returns the events that just became true. */
  update(current: number, duration: number): EventKind[] {
    if (this.last !== null) {
      const step = current - this.last
      if (step > 0 && step <= SEEK_JUMP) this.watched += step
    }
    this.last = current
    const events: EventKind[] = []
    const reached = (kind: EventKind, yes: boolean) => {
      if (yes && !this.sent.has(kind)) {
        this.sent.add(kind)
        events.push(kind)
      }
    }
    reached('start', true)
    if (duration > 0) {
      reached('half', this.watched >= duration * 0.5)
      reached('finish', this.watched >= duration * 0.75 && current >= duration * 0.95)
    }
    return events
  }

  /** The video went back to the start on its own. */
  looped(): void {
    this.last = null
  }
}
