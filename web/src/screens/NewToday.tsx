import { useState } from 'react'
import { usePaged } from '../feed/usePaged'
import { Message } from '../components/Problem'
import { api, type NewTab } from '../lib/api'
import { link } from '../lib/router'
import { ListFeed } from './ListFeed'

type Tab = NewTab | 'videos'
const TABS: { id: Tab; label: string; empty: string }[] = [
  { id: 'today', label: 'Today', empty: 'No new papers in the last two days. arXiv takes weekends and holidays off.' },
  { id: 'week', label: 'This week', empty: 'Nothing new this week yet.' },
  { id: 'rising', label: 'Rising', empty: 'No paper is gaining attention quickly right now.' },
  { id: 'videos', label: 'Videos', empty: 'The first videos are being made. Papers people ask for come first.' },
]
let lastTab: Tab = 'today'

export function NewToday() {
  const [tab, setTab] = useState<Tab>(lastTab)
  const select = (id: Tab) => {
    lastTab = id
    setTab(id)
  }
  return (
    <div className="with-tabs">
      <div className="tabs" role="tablist" aria-label="Which papers">
        {TABS.map(({ id, label }, i) => (
          <button
            key={id} type="button" role="tab" id={`tab-${id}`} aria-selected={tab === id} aria-controls="new-panel" tabIndex={tab === id ? 0 : -1}
            onClick={() => select(id)}
            onKeyDown={(event) => {
              const move = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0
              if (!move) return
              const next = TABS[(i + move + TABS.length) % TABS.length]!.id
              select(next)
              document.getElementById(`tab-${next}`)?.focus()
            }}
          >{label}</button>
        ))}
      </div>
      <div className="tab-panel" role="tabpanel" id="new-panel" aria-labelledby={`tab-${tab}`}>
        <TabFeed key={tab} tab={tab} />
      </div>
    </div>
  )
}

function TabFeed({ tab }: { tab: Tab }) {
  const list = usePaged(`new:${tab}`, (cursor) => (tab === 'videos' ? api.feedVideos(cursor) : api.feedNew(tab, cursor)))
  const { empty } = TABS.find((t) => t.id === tab)!
  return (
    <ListFeed
      list={list}
      empty={<Message topic="evaluation" title="Nothing here yet" body={empty}><a className="button primary" {...link('/')}>Go to For You</a></Message>}
      end={<Message topic="reasoning" title="You are all caught up" body="Come back tomorrow for the next batch."><a className="button primary" {...link('/')}>Go to For You</a></Message>}
    />
  )
}
