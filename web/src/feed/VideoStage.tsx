import { useCallback, useEffect, useRef, useState, type CSSProperties, type PointerEvent, type ReactNode } from 'react'
import type { Paper, Video } from '../types'
import { Icon } from '../components/Icon'
import { Gestures } from '../lib/gestures'
import { events, muted, prefs, setLiked, signal } from '../lib/state'
import { useDataSaver, useReducedMotion } from '../lib/env'
import { useStore } from '../lib/store'
import { clock } from '../lib/text'
import { plain } from '../lib/tex'
import { cueAt } from '../lib/vtt'
import { WatchTracker } from '../lib/watch'
import { playback, player } from './playback'
import { useCaptions } from './useCaptions'

export type Slot = 'active' | 'next' | 'previous'
type Props = {
  paper: Paper
  video: Video
  slot: Slot
  titleId: string
  onDetails: () => void
  onWatched: (seconds: number) => void
  children: ReactNode
}

export function VideoStage({ paper, video, slot, titleId, onDetails, onWatched, children }: Props) {
  const active = slot === 'active'
  const element = useRef<HTMLVideoElement>(null)
  const { captions: showCaptions } = useStore(prefs)
  const isMuted = useStore(muted)
  const dataSaver = useDataSaver()
  const reducedMotion = useReducedMotion()
  const autoplay = !dataSaver && !reducedMotion

  /** null: do what autoplay says. Otherwise what the viewer last chose. */
  const [wanted, setWanted] = useState<boolean | null>(null)
  const [playing, setPlaying] = useState(false)
  const [time, setTime] = useState(0)
  const [fast, setFast] = useState(false)
  const [broken, setBroken] = useState(false)
  const [heart, setHeart] = useState<{ x: number; y: number; key: number } | null>(null)
  const tracker = useRef(new WatchTracker())
  const latest = useRef({ paper, onWatched, onDetails, dataSaver })
  latest.current = { paper, onWatched, onDetails, dataSaver }

  const shouldPlay = active && !broken && (wanted ?? autoplay)
  const cues = useCaptions(video.captions, active && showCaptions)
  const cue = showCaptions ? cueAt(cues, time) : null

  // Set here instead of in the markup, so leaving the page gives the memory back at once.
  useEffect(() => {
    const v = element.current!
    v.src = video.url
    return () => {
      v.removeAttribute('src')
      v.load()
    }
  }, [video.url])

  const start = useCallback(async () => {
    const v = element.current
    if (!v) return
    v.muted = muted.get()
    try {
      await v.play()
    } catch (error) {
      if (!(error instanceof DOMException) || error.name !== 'NotAllowedError') return
      // Sound needs a tap on this page first. Go on silently, or show the play button.
      v.muted = true
      muted.set(true)
      await v.play().catch(() => setWanted(false))
    }
  }, [])

  useEffect(() => {
    if (shouldPlay) void start()
    else element.current?.pause()
  }, [shouldPlay, start])

  useEffect(() => {
    if (element.current) element.current.muted = isMuted
  }, [isMuted])

  useEffect(() => {
    if (active) return
    // Coming back starts from the beginning.
    setWanted(null)
    setTime(0)
    if (element.current?.currentTime) element.current.currentTime = 0
  }, [active])

  useEffect(() => {
    if (!active) return
    const onVisibility = () => {
      if (document.hidden) element.current?.pause()
      else if (shouldPlay) void start()
    }
    document.addEventListener('visibilitychange', onVisibility)
    return () => document.removeEventListener('visibilitychange', onVisibility)
  }, [active, shouldPlay, start])

  const seek = useCallback((to: number) => {
    const v = element.current
    if (!v) return
    v.currentTime = to
    setTime(to)
    playback.set({ paperId: latest.current.paper.id, time: to })
  }, [])

  const toggle = useCallback(() => setWanted(!shouldPlay), [shouldPlay])

  useEffect(() => {
    if (!active) return
    const own = { toggle, toggleSound: () => muted.set((m) => !m), seek }
    player.current = own
    return () => {
      if (player.current === own) player.current = null
    }
  }, [active, toggle, seek])

  useEffect(() => {
    if (!active) return
    playback.set({ paperId: paper.id, time: 0 })
    return () => playback.set((p) => (p?.paperId === paper.id ? null : p))
  }, [active, paper.id])

  const gestures = useRef<Gestures | null>(null)
  const act = useRef({ tap: () => {}, double: (_x: number, _y: number) => {} })
  act.current = {
    tap() {
      if (muted.get() && !soundChosen) {
        soundChosen = true
        muted.set(false)
        if (!shouldPlay) setWanted(true)
      } else toggle()
    },
    double(x, y) {
      setLiked(paper, true)
      setHeart({ x, y, key: Date.now() })
    },
  }
  useEffect(() => {
    const speed = (rate: number) => {
      if (element.current) element.current.playbackRate = rate
      setFast(rate > 1)
    }
    const g = new Gestures({
      tap: () => act.current.tap(),
      doubleTap: (x, y) => act.current.double(x, y),
      holdStart: () => speed(2),
      holdEnd: () => speed(1),
      swipeLeft: () => latest.current.onDetails(),
    })
    gestures.current = g
    return () => g.destroy()
  }, [])

  const at = (event: PointerEvent) => {
    const box = event.currentTarget.getBoundingClientRect()
    return [event.clientX - box.left, event.clientY - box.top, event.pointerId] as const
  }

  function onTime() {
    const v = element.current!
    if (!active) return
    setTime(v.currentTime)
    playback.set({ paperId: paper.id, time: v.currentTime })
    for (const kind of tracker.current.update(v.currentTime, v.duration || video.duration)) {
      events.add(paper.id, kind, kind === 'start' ? undefined : tracker.current.watched)
      if (kind !== 'start') signal(paper, kind as 'half' | 'finish')
      if (kind === 'half' && !latest.current.dataSaver) {
        navigator.serviceWorker?.controller?.postMessage({ type: 'keep-video', url: video.url })
      }
    }
    onWatched(tracker.current.watched)
  }

  function onEnded() {
    tracker.current.looped()
    seek(0)
    if (shouldPlay) void start()
  }

  const duration = video.duration
  return (
    <div className="stage video-stage">
      <div
        className="video-touch"
        onPointerDown={(e) => {
          if (e.button !== 0) return
          e.currentTarget.setPointerCapture?.(e.pointerId)
          gestures.current?.down(...at(e))
        }}
        onPointerMove={(e) => gestures.current?.move(...at(e))}
        onPointerUp={(e) => gestures.current?.up(...at(e))}
        onPointerCancel={() => gestures.current?.cancel()}
        onContextMenu={(e) => e.preventDefault()}
      >
        <video
          ref={element} playsInline muted poster={video.thumbnail} disablePictureInPicture
          preload={dataSaver ? 'none' : slot === 'previous' ? 'metadata' : 'auto'}
          aria-label={`Video: ${video.title}`}
          onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)}
          onTimeUpdate={onTime} onEnded={onEnded}
          onError={() => setBroken(true)}
        />
        {heart && (
          <span key={heart.key} className="heart-burst" style={{ left: heart.x, top: heart.y }} onAnimationEnd={() => setHeart(null)}>
            <Icon name="heart" size={96} filled />
          </span>
        )}
      </div>
      {active && !playing && !shouldPlay && !broken && (
        <button type="button" className="big-play" onClick={() => setWanted(true)} aria-label="Play video"><Icon name="play" size={40} filled /></button>
      )}
      {fast && <span className="speed" role="status">2x speed</span>}
      {broken && (
        <div className="broken" role="alert">
          <p>{navigator.onLine ? 'This video did not load.' : 'You are offline, and this video is not stored on this device.'}</p>
          <button
            type="button" className="button"
            onClick={() => {
              setBroken(false)
              element.current!.src = video.url
            }}
          >Try again</button>
        </div>
      )}
      <div className="top-controls">
        <button
          type="button" className="icon-button" aria-label={isMuted ? 'Turn sound on' : 'Turn sound off'}
          onClick={() => {
            soundChosen = true
            muted.set(!isMuted)
          }}
        ><Icon name={isMuted ? 'soundOff' : 'soundOn'} /></button>
        <button
          type="button" className="icon-button" aria-label="Captions" aria-pressed={showCaptions}
          onClick={() => prefs.set((p) => ({ ...p, captions: !p.captions }))}
        ><Icon name="captions" /></button>
      </div>
      <div className="overlay">
        <div className="overlay-text">
          {cue && <p className="caption"><span>{cue.text}</span></p>}
          <h2 id={titleId}>{plain(video.title || paper.title)}</h2>
          {video.takeaway && <p className="takeaway">{plain(video.takeaway)}</p>}
          {children}
        </div>
        <div className="scrub">
          <button type="button" className="icon-button small" onClick={toggle} aria-label={playing ? 'Pause' : 'Play'}>
            <Icon name={playing ? 'pause' : 'play'} size={18} filled={!playing} />
          </button>
          <input
            type="range" min={0} max={duration} step={0.1} value={Math.min(time, duration)}
            aria-label="Seek" aria-valuetext={`${clock(time)} of ${clock(duration)}`}
            style={{ '--done': `${duration ? (time / duration) * 100 : 0}%` } as CSSProperties}
            onChange={(e) => seek(Number(e.target.value))}
          />
          <span className="time">{clock(time)} / {clock(duration)}</span>
        </div>
      </div>
    </div>
  )
}

/** Once someone sets the sound themselves, a tap only plays and pauses. */
let soundChosen = false
export const resetSoundChoice = () => {
  soundChosen = false
  muted.set(true)
}
