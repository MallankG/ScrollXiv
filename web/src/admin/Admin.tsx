import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import type { TimelineEntry } from '../types'
import { ApiError, problemOf } from '../lib/api'
import { showToast } from '../lib/state'
import { arxivId, arxivUrl, clock, timeAgo } from '../lib/text'
import { plain, Tex } from '../lib/tex'
import { currentEntry } from '../feed/Details'
import { admin, token, type Job, type Report, type ReviewVideo } from './api'

const TABS = ['Review', 'Queue', 'Reports'] as const

export default function Admin() {
  const [signedIn, setSignedIn] = useState(() => !!token.get())
  const [tab, setTab] = useState<(typeof TABS)[number]>('Review')
  const signOut = useCallback(() => {
    token.clear()
    setSignedIn(false)
  }, [])
  if (!signedIn) return <SignIn onDone={() => setSignedIn(true)} />
  return (
    <div className="page admin-page">
      <header className="admin-head">
        <h1>Review desk</h1>
        <button type="button" className="button" onClick={signOut}>Sign out</button>
      </header>
      <div className="filters" role="group" aria-label="Sections">
        {TABS.map((t) => <button key={t} type="button" className="chip" aria-pressed={t === tab} onClick={() => setTab(t)}>{t}</button>)}
      </div>
      {tab === 'Review' && <Review onDenied={signOut} />}
      {tab === 'Queue' && <Queue onDenied={signOut} />}
      {tab === 'Reports' && <Reports onDenied={signOut} />}
    </div>
  )
}

function SignIn({ onDone }: { onDone: () => void }) {
  const [value, setValue] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    token.set(value.trim())
    try {
      await admin.review()
      onDone()
    } catch (e) {
      token.clear()
      setError(problemOf(e) === 'unauthorized' ? 'That token is not right.' : messageOf(e))
      setBusy(false)
    }
  }
  return (
    <form className="page sign-in stack" onSubmit={submit}>
      <h1>Review desk</h1>
      <p className="quiet">For the people who run this site. The token is forgotten when you close the tab.</p>
      <label className="field">Admin token<input type="password" autoComplete="off" required value={value} onChange={(e) => setValue(e.target.value)} /></label>
      {error && <p role="alert" className="error">{error}</p>}
      <button type="submit" className="button primary" disabled={busy || !value.trim()}>{busy ? 'Checking' : 'Sign in'}</button>
    </form>
  )
}

const messageOf = (error: unknown) => (error instanceof ApiError ? error.message : 'Something went wrong')

function useAdminList<T>(load: () => Promise<{ items: T[] }>, onDenied: () => void) {
  const [items, setItems] = useState<T[] | null>(null)
  const [error, setError] = useState('')
  const reload = useCallback(async () => {
    try {
      setItems((await load()).items)
      setError('')
    } catch (e) {
      if (problemOf(e) === 'unauthorized') onDenied()
      else setError(messageOf(e))
    }
  }, [load, onDenied])
  useEffect(() => void reload(), [reload])
  return { items, error, reload, setItems }
}

function ListState({ items, error, empty, reload }: { items: unknown[] | null; error: string; empty: string; reload: () => void }) {
  if (error) return <p role="alert" className="notice">{error}. <button type="button" className="text-button" onClick={reload}>Try again</button></p>
  if (!items) return <p role="status" className="quiet">Loading</p>
  return items.length ? null : <p className="quiet">{empty}</p>
}

function Review({ onDenied }: { onDenied: () => void }) {
  const { items, error, reload, setItems } = useAdminList(admin.review, onDenied)
  return (
    <>
      <ListState items={items} error={error} reload={reload} empty="No videos are waiting for review." />
      {items?.map((video) => (
        <ReviewCard key={video.id} video={video} onDone={() => setItems((all) => all?.filter((v) => v.id !== video.id) ?? null)} />
      ))}
    </>
  )
}

function ReviewCard({ video, onDone }: { video: ReviewVideo; onDone: () => void }) {
  const player = useRef<HTMLVideoElement>(null)
  const [time, setTime] = useState(0)
  const [note, setNote] = useState('')
  const [scene, setScene] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [redone, setRedone] = useState<string[]>([])
  const scenes = [...new Set(video.timeline.map((t) => t.scene))]
  const current = video.timeline.length ? currentEntry(video.timeline, time) : null

  async function run(action: () => Promise<unknown>, done: string, after: () => void) {
    setBusy(true)
    setError('')
    try {
      await action()
      showToast(done)
      after()
    } catch (e) {
      setError(messageOf(e))
    } finally {
      setBusy(false)
    }
  }
  const seek = (entry: TimelineEntry) => {
    if (player.current) player.current.currentTime = entry.start
    setTime(entry.start)
  }

  return (
    <article className="review" aria-label={video.title}>
      <div className="review-video">
        <video ref={player} controls playsInline preload="metadata" poster={video.thumbnail} src={video.url} onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}>
          <track kind="captions" src={video.captions} srcLang="en" label="English" default />
        </video>
        <p className="quiet">{clock(video.duration)}, {video.width} × {video.height}, {video.model}, prompt {video.prompt_version}, made {timeAgo(video.created_at)}</p>
      </div>
      <div className="review-text">
        <h2>{video.title}</h2>
        <p>{video.takeaway}</p>
        <p className="quiet"><a href={arxivUrl({ id: video.paper_id })} target="_blank" rel="noreferrer">{plain(video.paper_title)}</a></p>
        <ol className="script">
          {scenes.map((id) => {
            const info = video.scenes.find((s) => s.id === id)
            return (
              <li key={id}>
                <h3>Scene {id.replace(/^s/, '')} <span className="quiet">{[info?.template, info?.used_fallback && 'used the simple fallback', redone.includes(id) && 'redo queued'].filter(Boolean).join(', ')}</span></h3>
                {video.timeline.filter((t) => t.scene === id).map((entry) => (
                  <div key={entry.beat} className="script-line" aria-current={entry === current || undefined}>
                    <button type="button" onClick={() => seek(entry)}><time>{clock(entry.start)}</time> {entry.say}</button>
                    {entry.sources.length ? (
                      entry.sources.map((s) => <blockquote key={s.id}><cite>{s.section}</cite> <Tex>{s.text}</Tex></blockquote>)
                    ) : <p className="error">No source</p>}
                  </div>
                ))}
              </li>
            )
          })}
        </ol>
        <label className="field">Note<textarea rows={2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Needed to redo a scene or reject" /></label>
        {error && <p role="alert" className="error">{error}</p>}
        <div className="buttons">
          <button type="button" className="button primary" disabled={busy} onClick={() => run(() => admin.approve(video.id), 'Published', onDone)}>Approve and publish</button>
          <button type="button" className="button danger" disabled={busy || !note.trim()} onClick={() => run(() => admin.reject(video.id, note.trim()), 'Rejected', onDone)}>Reject</button>
          <select className="chip" aria-label="Scene to redo" value={scene} onChange={(e) => setScene(e.target.value)}>
            <option value="">Choose a scene</option>
            {scenes.map((id) => <option key={id} value={id}>Scene {id.replace(/^s/, '')}</option>)}
          </select>
          <button
            type="button" className="button" disabled={busy || !scene || !note.trim()}
            onClick={() => run(() => admin.redo(video.id, scene, note.trim()), 'Scene added to the queue', () => {
              setRedone((all) => [...all, scene])
              setNote('')
              setScene('')
            })}
          >Redo scene</button>
        </div>
      </div>
    </article>
  )
}

const KIND: Record<Job['kind'], string> = { make_video: 'Make video', redo_scene: 'Redo scene' }

function Queue({ onDenied }: { onDenied: () => void }) {
  const { items, error, reload } = useAdminList(admin.queue, onDenied)
  const [text, setText] = useState('')
  const [problem, setProblem] = useState('')
  async function add(event: FormEvent) {
    event.preventDefault()
    const id = arxivId(text)
    if (!id) return setProblem('That is not an arXiv id or link.')
    try {
      await admin.add(id)
      setText('')
      setProblem('')
      showToast(`${id} is first in line`)
      void reload()
    } catch (e) {
      setProblem(messageOf(e))
    }
  }
  return (
    <>
      <form className="add-paper" onSubmit={add}>
        <label className="field">Make a video for<input value={text} onChange={(e) => setText(e.target.value)} placeholder="1706.03762 or an arXiv link" required /></label>
        <button type="submit" className="button primary">Add to queue</button>
      </form>
      {problem && <p role="alert" className="error">{problem}</p>}
      <ListState items={items} error={error} reload={reload} empty="The queue is empty." />
      {!!items?.length && (
        <Table head={['Paper', 'Job', 'Status', 'Priority', 'Tries', 'Updated']}>
          {items.map((job) => (
            <tr key={job.id}>
              <td><a href={`/abs/${job.paper_id}`}>{plain(job.paper_title ?? job.paper_id)}</a>{job.error && <p className="error">{job.error}</p>}</td>
              <td>{KIND[job.kind] ?? job.kind}</td>
              <td><span className={`status ${job.status}`}>{job.status}</span></td>
              <td>{Math.round(job.priority * 10) / 10}</td>
              <td>{job.attempts}</td>
              <td>{timeAgo(job.updated_at)}</td>
            </tr>
          ))}
        </Table>
      )}
    </>
  )
}

function Reports({ onDenied }: { onDenied: () => void }) {
  const { items, error, reload } = useAdminList<Report>(admin.reports, onDenied)
  const [problem, setProblem] = useState('')
  const resolve = (id: number) => admin.resolve(id).then(reload, (e: unknown) => setProblem(messageOf(e)))
  return (
    <>
      {problem && <p role="alert" className="error">{problem}</p>}
      <ListState items={items} error={error} reload={reload} empty="No reports. Nice." />
      {!!items?.length && (
        <Table head={['Paper', 'Problem', 'Sent', '']}>
          {items.map((report) => (
            <tr key={report.id} className={report.resolved_at ? 'done' : undefined}>
              <td><a href={`/abs/${report.paper_id}`}>{plain(report.paper_title ?? report.paper_id)}</a></td>
              <td><strong>{report.reason}</strong>{report.details && <p>{report.details}</p>}</td>
              <td>{timeAgo(report.created_at)}</td>
              <td>{report.resolved_at ? 'Resolved' : <button type="button" className="button" onClick={() => void resolve(report.id)}>Resolve</button>}</td>
            </tr>
          ))}
        </Table>
      )}
    </>
  )
}

const Table = ({ head, children }: { head: string[]; children: ReactNode }) => (
  <div className="table-wrap" tabIndex={0} role="region" aria-label="Table">
    <table>
      <thead><tr>{head.map((h) => <th key={h} scope="col">{h || <span className="sr-only">Actions</span>}</th>)}</tr></thead>
      <tbody>{children}</tbody>
    </table>
  </div>
)
