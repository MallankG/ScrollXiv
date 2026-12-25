export type GestureHandlers = {
  tap: () => void
  doubleTap: (x: number, y: number) => void
  holdStart: () => void
  holdEnd: () => void
  swipeLeft: () => void
}

const DOUBLE_TAP_MS = 260
const HOLD_MS = 400
const MOVE_PX = 12
const SWIPE_PX = 60

/** Tells tap, double-tap, hold and swipe left apart. Vertical movement is left to the browser's scrolling. */
export class Gestures {
  private readonly on: GestureHandlers
  private start: { x: number; y: number; id: number } | null = null
  private moved = false
  private holding = false
  private holdTimer: ReturnType<typeof setTimeout> | undefined
  private tapTimer: ReturnType<typeof setTimeout> | undefined

  constructor(on: GestureHandlers) {
    this.on = on
  }

  down(x: number, y: number, id: number): void {
    if (this.start) return // a second finger
    this.start = { x, y, id }
    this.moved = false
    this.holdTimer = setTimeout(() => {
      this.holding = true
      this.on.holdStart()
    }, HOLD_MS)
  }

  move(x: number, y: number, id: number): void {
    if (this.start?.id !== id || this.moved) return
    if (Math.hypot(x - this.start.x, y - this.start.y) > MOVE_PX) {
      this.moved = true
      this.endHold()
    }
  }

  up(x: number, y: number, id: number): void {
    if (this.start?.id !== id) return
    const dx = x - this.start.x
    const dy = y - this.start.y
    this.start = null
    if (this.endHold()) return
    if (this.moved) {
      if (dx < -SWIPE_PX && Math.abs(dx) > Math.abs(dy) * 1.5) this.on.swipeLeft()
      return
    }
    if (this.tapTimer !== undefined) {
      clearTimeout(this.tapTimer)
      this.tapTimer = undefined
      this.on.doubleTap(x, y)
      return
    }
    this.tapTimer = setTimeout(() => {
      this.tapTimer = undefined
      this.on.tap()
    }, DOUBLE_TAP_MS)
  }

  /** The browser took over, for example to scroll. */
  cancel(): void {
    this.start = null
    this.endHold()
  }

  destroy(): void {
    this.cancel()
    clearTimeout(this.tapTimer)
    this.tapTimer = undefined
  }

  private endHold(): boolean {
    clearTimeout(this.holdTimer)
    const was = this.holding
    this.holding = false
    if (was) this.on.holdEnd()
    return was
  }
}
