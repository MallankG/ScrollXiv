import { useEffect, useMemo, useState } from 'react'
import { Feed } from '../feed/Feed'
import { Message } from '../components/Problem'
import { PaperRow } from '../components/PaperRow'
import { api } from '../lib/api'
import { link, navigate } from '../lib/router'
import { library } from '../lib/state'
import { useStore } from '../lib/store'
import { useOnline } from '../lib/env'
import { toEntry } from './ListFeed'
import { BackButton } from './PaperPage'

const PER_REQUEST = 50

/** Saved papers live in this browser, so they open without a connection. New videos and counts are fetched when possible. */
export function Saved({ open }: { open: string | null }) {
  const { saved } = useStore(library)
  const online = useOnline()

  useEffect(() => {
    if (!online) return
    const ids = library.get().saved.map((p) => p.id)
    for (let i = 0; i < ids.length; i += PER_REQUEST) {
      api.papers(ids.slice(i, i + PER_REQUEST)).then(({ items }) => {
        const fresh = new Map(items.map((p) => [p.id, p]))
        library.set((l) => ({ ...l, saved: l.saved.map((p) => ({ ...p, ...fresh.get(p.id) })) }))
      }, () => {}) // the stored copies are good enough
    }
  }, [online])

  if (open && saved.some((p) => p.id === open)) return <SavedFeed key={open} open={open} />
  if (!saved.length) {
    return (
      <Message topic="agents" title="Nothing saved yet" body="Tap Save on any paper to keep it here. Saved papers stay on this device and work offline.">
        <a className="button primary" {...link('/')}>Find something to save</a>
      </Message>
    )
  }
  return (
    <div className="page">
      <h1>Saved</h1>
      <p className="quiet">{saved.length === 1 ? '1 paper' : `${saved.length} papers`}, kept on this device.</p>
      <div className="rows">{saved.map((p) => <PaperRow key={p.id} paper={p} to={`/saved?open=${encodeURIComponent(p.id)}`} />)}</div>
    </div>
  )
}

function SavedFeed({ open }: { open: string }) {
  // A fixed list, so removing the paper on screen does not pull it away.
  const [papers] = useState(() => library.get().saved)
  const entries = useMemo(() => papers.map(toEntry), [papers])
  const [index, setIndex] = useState(() => papers.findIndex((p) => p.id === open))
  return (
    <div className="with-back">
      <BackButton to="/saved" />
      <Feed
        entries={entries} index={index} onIndex={setIndex}
        end={<Message topic="agents" title="That was your last saved paper"><button type="button" className="button primary" onClick={() => navigate('/saved', { replace: true })}>Back to Saved</button></Message>}
      />
    </div>
  )
}
