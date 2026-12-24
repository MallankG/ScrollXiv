import type { Paper } from '../types'
import { authorLine, timeAgo } from '../lib/text'
import { plain } from '../lib/tex'
import { link } from '../lib/router'
import { topicLabel } from '../lib/topics'
import { Figure } from '../figures/Figure'
import { Icon } from './Icon'

/** One paper in a list. `to` opens it. */
export function PaperRow({ paper, to }: { paper: Paper; to: string }) {
  const facts = [
    paper.topics[0] && topicLabel(paper.topics[0]),
    timeAgo(paper.published_at),
    paper.votes > 0 && `${paper.votes} vote${paper.votes === 1 ? '' : 's'}`,
    paper.code_url && 'has code',
  ].filter(Boolean)
  return (
    <a className="row" {...link(to)}>
      <span className="row-art">
        {paper.video ? <img src={paper.video.thumbnail} alt="" loading="lazy" /> : <Figure topic={paper.topics[0]} seed={paper.id} />}
        {paper.video && <span className="row-play"><Icon name="play" size={14} filled /><span className="sr-only">Has a video</span></span>}
      </span>
      <span className="row-text">
        <strong>{plain(paper.title)}</strong>
        <span>{authorLine(paper.authors)}</span>
        <span className="quiet">{facts.join(', ')}</span>
      </span>
    </a>
  )
}
