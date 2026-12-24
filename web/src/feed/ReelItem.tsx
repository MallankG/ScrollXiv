import { memo, useId, useState, type ReactNode } from 'react'
import type { Paper } from '../types'
import type { Explanation } from '../recommender'
import { Dialog } from '../components/Dialog'
import { Icon } from '../components/Icon'
import { Figure } from '../figures/Figure'
import { isRequested, library, openedPaper, requestVideo } from '../lib/state'
import { useStore } from '../lib/store'
import { arxivUrl, authorLine, timeAgo } from '../lib/text'
import { plain, Tex } from '../lib/tex'
import { topicLabel } from '../lib/topics'
import { link } from '../lib/router'
import { Rail } from './Rail'
import { VideoStage, type Slot } from './VideoStage'

export type Entry = { paper: Paper; why?: Explanation }

type Props = {
  entry: Entry
  slot: Slot | 'near'
  place: number
  total: number
  onDetails: () => void
  onReport: () => void
  onNotInterested: () => void
  onWatched: (seconds: number) => void
}

export const ReelItem = memo(function ReelItem({ entry, slot, place, total, onDetails, onReport, onNotInterested, onWatched }: Props) {
  const { paper, why } = entry
  const titleId = useId()
  const active = slot === 'active'
  const video = paper.video
  return (
    <article className={`reel ${active ? 'active' : ''}`} aria-labelledby={titleId} aria-posinset={place} aria-setsize={total} inert={!active} data-paper={paper.id}>
      {video && slot !== 'near' ? (
        <VideoStage paper={paper} video={video} slot={slot} titleId={titleId} onDetails={onDetails} onWatched={onWatched}>
          <Byline paper={paper} />
          <Reason paper={paper} why={why} />
          <p className="ai-label">AI-generated. May contain mistakes. <button type="button" className="text-button" onClick={onReport}>Report</button></p>
        </VideoStage>
      ) : (
        <CardStage paper={paper} titleId={titleId} onDetails={onDetails}><Reason paper={paper} why={why} /></CardStage>
      )}
      <Rail paper={paper} onDetails={onDetails} onNotInterested={onNotInterested} />
    </article>
  )
})

const ArxivLink = ({ paper, className }: { paper: Paper; className: string }) => (
  <a className={className} href={arxivUrl(paper)} target="_blank" rel="noreferrer" onClick={() => openedPaper(paper)}>
    Read on arXiv <Icon name="out" size={16} />
  </a>
)

function Byline({ paper }: { paper: Paper }) {
  return (
    <p className="byline">
      <span>{[authorLine(paper.authors, 1), ...paper.topics.slice(0, 1).map(topicLabel)].join(', ')}</span>
      <ArxivLink paper={paper} className="inline-link" />
    </p>
  )
}

function CardStage({ paper, titleId, onDetails, children }: { paper: Paper; titleId: string; onDetails: () => void; children: ReactNode }) {
  const requested = isRequested(useStore(library), paper.id)
  const [from, setFrom] = useState<[number, number] | null>(null)
  const title = plain(paper.title)
  return (
    <div
      className="stage card-stage"
      onPointerDown={(e) => setFrom([e.clientX, e.clientY])}
      onPointerUp={(e) => {
        if (from && from[0] - e.clientX > 60 && Math.abs(e.clientX - from[0]) > 1.5 * Math.abs(e.clientY - from[1])) onDetails()
        setFrom(null)
      }}
      onPointerCancel={() => setFrom(null)}
    >
      <Figure topic={paper.topics[0]} seed={paper.id} />
      <div className="card-text">
        <h2 id={titleId} className={title.length > 95 ? 'long' : undefined}>{title}</h2>
        {paper.summary && <p className="summary"><Tex>{paper.summary}</Tex></p>}
        <p className="byline">
          <span>{authorLine(paper.authors)}, {timeAgo(paper.published_at)}</span>
          <span className="topics">
            {paper.topics.slice(0, 2).map((t) => <a key={t} {...link(`/search?topic=${t}`)}>{topicLabel(t)}</a>)}
          </span>
        </p>
        {children}
        <div className="buttons">
          <ArxivLink paper={paper} className="button primary" />
          {!paper.video && (
            <button type="button" className="button" disabled={requested} onClick={() => requestVideo(paper)}>
              {requested ? <><Icon name="check" size={16} /> Video requested</> : 'Want a video'}
            </button>
          )}
        </div>
      </div>
    </div>
  )
}

/** The short reason is the button, so people learn why without opening anything. */
function Reason({ paper, why }: { paper: Paper; why?: Explanation }) {
  const [open, setOpen] = useState(false)
  const short = why?.short ?? paper.reason
  if (!short) return null
  return (
    <>
      <button type="button" className="reason" onClick={() => setOpen(true)} aria-label={`${plain(short)}. Why am I seeing this?`}>
        <Icon name="info" size={16} /><span>{plain(short)}</span>
      </button>
      {open && (
        <Dialog title="Why am I seeing this?" onClose={() => setOpen(false)}>
          <ul className="reasons">{(why?.reasons ?? [short]).map((r) => <li key={r}>{plain(r)}</li>)}</ul>
          <p className="quiet">
            {why
              ? 'Your feed is worked out on this device from the topics you picked and what you watch, like, save and skip.'
              : 'This list is the same for everyone. It is ordered by votes, new code stars and how recent the paper is.'}
          </p>
          <a className="button" {...link('/settings')}>Change topics or reset my feed</a>
        </Dialog>
      )}
    </>
  )
}
