import { useMemo, type ReactNode } from 'react'
import type { Paper } from '../types'
import { Feed } from '../feed/Feed'
import type { Entry } from '../feed/ReelItem'
import type { Paged } from '../feed/usePaged'
import { Loading, Message, ProblemPanel } from '../components/Problem'

type Props = { list: Paged & { more: () => void; retry: () => void; setIndex: (i: number) => void }; empty: ReactNode; end: ReactNode }

const entries = new WeakMap<Paper, Entry>()
export function toEntry(paper: Paper): Entry {
  let entry = entries.get(paper)
  if (!entry) entries.set(paper, (entry = { paper }))
  return entry
}

/** A list from the server as a swipeable feed, with its loading, empty and error states. */
export function ListFeed({ list, empty, end }: Props) {
  const items = useMemo(() => list.items.map(toEntry), [list.items])
  if (!items.length) {
    if (list.status === 'problem') return <ProblemPanel problem={list.problem ?? 'failed'} onRetry={list.retry} />
    if (list.status === 'ready') return empty
    return <Loading />
  }
  return (
    <Feed
      entries={items} index={list.index} onIndex={list.setIndex} onNearEnd={list.more}
      end={
        list.status === 'problem' ? (
          <Message topic="safety" title="More papers did not load" body={list.problem === 'offline' ? 'You are offline.' : 'Please try again in a moment.'}>
            <button type="button" className="button primary" onClick={list.retry}>Try again</button>
          </Message>
        ) : list.cursor ? <Loading label="Loading more papers" /> : end
      }
    />
  )
}
