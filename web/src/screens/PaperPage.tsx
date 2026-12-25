import { useMemo, useState } from 'react'
import { useDetail } from '../feed/details'
import { Feed } from '../feed/Feed'
import { Loading, Message, ProblemPanel } from '../components/Problem'
import { Icon } from '../components/Icon'
import { goBack, link } from '../lib/router'
import { arxivUrl } from '../lib/text'
import { toEntry } from './ListFeed'

/** One paper with its details open. Similar papers follow below it. */
export function PaperPage({ id }: { id: string }) {
  const { detail, problem, retry } = useDetail(id)
  const [index, setIndex] = useState(0)
  const entries = useMemo(() => detail && [detail, ...detail.similar.filter((p) => p.id !== detail.id)].map(toEntry), [detail])
  return (
    <div className="with-back">
      <BackButton to="/" />
      {entries ? (
        <Feed
          entries={entries} index={index} onIndex={setIndex} detailsOpen
          end={<Message topic="reasoning" title="Those are the closest papers" body="Search or open your feed for more."><a className="button primary" {...link('/')}>Go to For You</a><a className="button" {...link('/search')}>Search</a></Message>}
        />
      ) : problem ? (
        <ProblemPanel problem={problem} onRetry={problem === 'not_found' ? undefined : retry}>
          <a className="button" href={arxivUrl({ id })} target="_blank" rel="noreferrer">Look on arXiv</a>
        </ProblemPanel>
      ) : (
        <Loading label="Loading the paper" />
      )}
    </div>
  )
}

export const BackButton = ({ to }: { to: string }) => (
  <button type="button" className="icon-button back" onClick={() => goBack(to)} aria-label="Back"><Icon name="back" /></button>
)
