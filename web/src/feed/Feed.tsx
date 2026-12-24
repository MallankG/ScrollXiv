import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import type { Paper } from '../types'
import { Dialog } from '../components/Dialog'
import { Icon } from '../components/Icon'
import { ReportDialog } from '../components/Report'
import { events, isLiked, isSaved, library, notInterested, prefs, profile, seen, setLiked, setSaved, signal } from '../lib/state'
import { useReducedMotion, useWide } from '../lib/env'
import { SKIP_WITHIN_MS } from '../lib/watch'
import { Details } from './Details'
import { player } from './playback'
import { ReelItem, type Entry } from './ReelItem'

/** Shown this long, an item counts as seen even if the page closes. */
const SEEN_AFTER_MS = 1000
/** Cards this close to the screen are drawn. Players only exist right next to it. */
const DRAWN = 2
const LOAD_MORE_WITHIN = 5

type Props = {
  entries: Entry[]
  index: number
  onIndex: (index: number) => void
  onNearEnd?: () => void
  /** What comes after the last item. */
  end: ReactNode
  detailsOpen?: boolean
}

export function Feed({ entries, index, onIndex, onNearEnd, end, detailsOpen = false }: Props) {
  const scroller = useRef<HTMLDivElement>(null)
  const wide = useWide()
  const reducedMotion = useReducedMotion()
  const [sheet, setSheet] = useState(detailsOpen)
  const [reporting, setReporting] = useState<Paper | null>(null)
  const watched = useRef(0)
  const state = useRef({ index, count: entries.length })
  state.current = { index, count: entries.length }
  const current = entries[index]?.paper

  const go = useCallback(
    (to: number) => {
      const box = scroller.current
      const target = Math.max(0, Math.min(state.current.count, to))
      box?.scrollTo({ top: target * box.clientHeight, behavior: reducedMotion ? 'instant' : 'smooth' })
    },
    [reducedMotion],
  )

  // Start at the right item, and stay on it when the window changes size.
  useLayoutEffect(() => {
    const box = scroller.current!
    const align = () => box.scrollTo({ top: state.current.index * box.clientHeight, behavior: 'instant' })
    align()
    if (typeof ResizeObserver === 'undefined') return
    let height = box.clientHeight
    const observer = new ResizeObserver(() => {
      if (box.clientHeight === height) return
      height = box.clientHeight
      align()
    })
    observer.observe(box)
    return () => observer.disconnect()
  }, [])

  function onScroll() {
    const box = scroller.current!
    if (!box.clientHeight) return
    const next = Math.max(0, Math.min(entries.length, Math.round(box.scrollTop / box.clientHeight)))
    if (next !== index) onIndex(next)
  }

  useEffect(() => {
    if (index >= entries.length - LOAD_MORE_WITHIN) onNearEnd?.()
  }, [index, entries.length, onNearEnd])

  // What the viewer does with an item: seen after a second, skipped when they move on quickly.
  const currentId = current?.id
  useEffect(() => {
    if (!current) return
    const paper = current
    const place = index
    const since = Date.now()
    watched.current = 0
    events.add(paper.id, 'impression')
    const timer = setTimeout(() => seen(paper.id), SEEN_AFTER_MS)
    return () => {
      clearTimeout(timer)
      const movedOn = state.current.index > place
      if (!movedOn) return
      seen(paper.id)
      const reacted = profile.get().signals.some((s) => s.id === paper.id)
      if (Date.now() - since < SKIP_WITHIN_MS && !reacted) {
        signal(paper, 'skip')
        events.add(paper.id, 'skip', watched.current)
      }
    }
    // Only a different paper on screen matters, not a refreshed copy of the same one.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentId])

  const openDetails = useCallback(() => {
    const paper = entries[state.current.index]?.paper
    if (paper) events.add(paper.id, 'open_sources')
    if (wide) document.querySelector<HTMLElement>('.side-panel')?.focus()
    else setSheet(true)
  }, [entries, wide])

  const hide = useCallback(() => {
    const paper = entries[state.current.index]?.paper
    if (!paper) return
    notInterested(paper)
    go(state.current.index + 1)
  }, [entries, go])

  const report = useCallback(() => setReporting(entries[state.current.index]?.paper ?? null), [entries])
  const onWatched = useCallback((seconds: number) => void (watched.current = seconds), [])

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const target = event.target as HTMLElement
      if (event.ctrlKey || event.metaKey || event.altKey || document.querySelector('dialog[open]')) return
      if (target.closest('input, textarea, select, summary, [contenteditable]')) return
      if (target.closest('.side-panel') && event.key !== 'j' && event.key !== 'k') return
      const paper = entries[state.current.index]?.paper
      const actions: Record<string, (() => void) | undefined> = {
        ArrowDown: () => go(state.current.index + 1),
        ArrowUp: () => go(state.current.index - 1),
        m: () => player.current?.toggleSound(),
        c: () => prefs.set((p) => ({ ...p, captions: !p.captions })),
        l: paper && (() => setLiked(paper, !isLiked(library.get(), paper.id))),
        s: paper && (() => setSaved(paper, !isSaved(library.get(), paper.id))),
        d: paper && openDetails,
      }
      actions['PageDown'] = actions['j'] = actions['ArrowDown']
      actions['PageUp'] = actions['k'] = actions['ArrowUp']
      if (!target.closest('button, a')) actions[' '] = () => player.current?.toggle()
      const action = actions[event.key]
      if (!action || event.repeat && event.key.length === 1) return
      event.preventDefault()
      action()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [entries, go, openDetails])

  return (
    <div className={`feed-layout ${sheet && !wide ? 'with-sheet' : ''}`}>
      <div className="feed-column">
        <div className="feed" ref={scroller} onScroll={onScroll} role="feed" aria-label="Papers" tabIndex={-1}>
          {entries.map((entry, i) => {
            const far = Math.abs(i - index)
            if (far > DRAWN) return <div className="reel" key={entry.paper.id} />
            return (
              <ReelItem
                key={entry.paper.id} entry={entry} place={i + 1} total={entries.length}
                slot={far === 0 ? 'active' : far > 1 ? 'near' : i > index ? 'next' : 'previous'}
                onDetails={openDetails} onReport={report} onNotInterested={hide} onWatched={onWatched}
              />
            )
          })}
          <div className="reel feed-end" inert={index < entries.length}>{end}</div>
        </div>
        <div className="feed-steps">
          <button type="button" className="icon-button" onClick={() => go(index - 1)} disabled={index === 0} aria-label="Previous paper"><Icon name="up" /></button>
          <button type="button" className="icon-button" onClick={() => go(index + 1)} disabled={index >= entries.length} aria-label="Next paper"><Icon name="down" /></button>
        </div>
      </div>
      <p className="sr-only" aria-live="polite">{current ? `${index + 1} of ${entries.length}: ${current.title}` : 'End of the list'}</p>
      {wide && (
        <aside className="side-panel" aria-label="Paper details" tabIndex={-1}>
          {current && <Details key={current.id} paper={current} delay={400} onReport={report} />}
        </aside>
      )}
      {!wide && sheet && current && (
        <Dialog title={current.video ? 'Sources and details' : 'Details'} className="sheet" onClose={() => setSheet(false)}>
          <Details paper={current} sourcesFirst onReport={report} />
        </Dialog>
      )}
      {reporting && <ReportDialog paper={reporting} onClose={() => setReporting(null)} />}
    </div>
  )
}
