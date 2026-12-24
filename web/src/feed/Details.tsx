import type { Paper, TimelineEntry } from '../types'
import { openedPaper } from '../lib/state'
import { useStore } from '../lib/store'
import { arxivUrl, clock, safeUrl, timeAgo } from '../lib/text'
import { plain, Tex } from '../lib/tex'
import { topicLabel } from '../lib/topics'
import { Icon } from '../components/Icon'
import { PaperRow } from '../components/PaperRow'
import { useDetail } from './details'
import { playback, player } from './playback'

type Props = { paper: Paper; delay?: number; /** On phones, where space is short. */ sourcesFirst?: boolean; onReport: () => void }

export function Details({ paper, delay, sourcesFirst = false, onReport }: Props) {
  const { detail, problem, retry } = useDetail(paper.id, delay)
  const code = safeUrl(paper.code_url)
  const sources = detail && paper.video && detail.timeline.length > 0 && <Sources paper={paper} timeline={detail.timeline} />
  return (
    <div className="details">
      {sourcesFirst && sources}
      <h3 className="details-title">{plain(paper.title)}</h3>
      {paper.video?.takeaway && <p>{plain(paper.video.takeaway)}</p>}
      <p className="quiet">{paper.authors.join(', ')}</p>
      <p className="quiet">{[timeAgo(paper.published_at), ...paper.topics.map(topicLabel)].filter(Boolean).join(', ')}</p>
      <div className="buttons">
        <a className="button primary" href={safeUrl(detail?.arxiv_url) ?? arxivUrl(paper)} target="_blank" rel="noreferrer" onClick={() => openedPaper(paper)}>
          Read on arXiv <Icon name="out" size={18} />
        </a>
        {code && <a className="button" href={code} target="_blank" rel="noreferrer">Code <Icon name="out" size={18} /></a>}
      </div>

      {problem && (
        <p role="alert" className="notice">
          {problem === 'offline' ? 'The rest of the details need a connection.' : 'The rest of the details did not load.'}{' '}
          <button type="button" className="text-button" onClick={retry}>Try again</button>
        </p>
      )}
      {!detail && !problem && <p role="status" className="quiet">Loading details</p>}

      {!sourcesFirst && sources}
      {detail && (
        <section>
          <h4>Abstract</h4>
          <p className="abstract">{detail.abstract ? <Tex>{detail.abstract}</Tex> : 'No abstract is available. Read it on arXiv instead.'}</p>
        </section>
      )}
      {detail && detail.similar.length > 0 && (
        <section>
          <h4>Similar papers</h4>
          <div className="rows">{detail.similar.map((p) => <PaperRow key={p.id} paper={p} to={`/abs/${p.id}`} />)}</div>
        </section>
      )}
      <p className="quiet fine-print">
        {paper.video ? 'The video is AI-generated and may contain mistakes. ' : 'The drawing on the card is decoration, not a figure from the paper. '}
        <button type="button" className="text-button" onClick={onReport}>Report a problem</button>
      </p>
    </div>
  )
}

export function currentEntry(timeline: TimelineEntry[], time: number): TimelineEntry {
  // Between two sentences the last one spoken stays, so the panel does not flicker.
  return timeline.findLast((entry) => entry.start <= time) ?? timeline[0]!
}

function Sources({ paper, timeline }: { paper: Paper; timeline: TimelineEntry[] }) {
  const now = useStore(playback)
  const time = now?.paperId === paper.id ? now.time : 0
  const current = currentEntry(timeline, time)
  return (
    <section>
      <h4>Where this comes from</h4>
      <div className="now-playing">
        <p className="said">{current.say}</p>
        <Passages entry={current} />
      </div>
      <details className="transcript">
        <summary>All sentences and their sources</summary>
        <ol>
          {timeline.map((entry) => (
            <li key={entry.beat} aria-current={entry === current || undefined}>
              <button type="button" onClick={() => player.current?.seek(entry.start)}>
                <span className="sr-only">Play from </span><time>{clock(entry.start)}</time> {entry.say}
              </button>
              <Passages entry={entry} />
            </li>
          ))}
        </ol>
      </details>
    </section>
  )
}

function Passages({ entry }: { entry: TimelineEntry }) {
  if (!entry.sources.length) return <p className="quiet">No source is linked to this sentence.</p>
  return entry.sources.map((source) => (
    <figure className="passage" key={source.id}>
      <figcaption>{source.section || 'From the paper'}</figcaption>
      <blockquote><Tex>{source.text}</Tex>{source.text.length >= 300 && '…'}</blockquote>
    </figure>
  ))
}
