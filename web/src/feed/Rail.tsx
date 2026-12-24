import type { Paper } from '../types'
import { Icon, type IconName } from '../components/Icon'
import { counts, countsFor, isLiked, isSaved, library, setLiked, setSaved, share } from '../lib/state'
import { useStore } from '../lib/store'
import { shortNumber } from '../lib/text'

type Props = { paper: Paper; onDetails: () => void; onNotInterested: () => void }

export function Rail({ paper, onDetails, onNotInterested }: Props) {
  const mine = useStore(library)
  const { likes, saves } = countsFor(useStore(counts), paper)
  const liked = isLiked(mine, paper.id)
  const saved = isSaved(mine, paper.id)
  return (
    <div className="rail">
      <RailButton icon="heart" label="Like" count={likes} on={liked} onClick={() => setLiked(paper, !liked)} />
      <RailButton icon="bookmark" label="Save" count={saves} on={saved} onClick={() => setSaved(paper, !saved)} />
      <RailButton icon="quote" label={paper.video ? 'Sources' : 'Abstract'} onClick={onDetails} />
      <RailButton icon="share" label="Share" onClick={() => void share(paper)} />
      <RailButton icon="hide" label="Not interested" onClick={onNotInterested} />
    </div>
  )
}

type ButtonProps = { icon: IconName; label: string; count?: number; on?: boolean; onClick: () => void }

function RailButton({ icon, label, count, on, onClick }: ButtonProps) {
  const text = count ? shortNumber(count) : label
  return (
    <button type="button" className={`rail-button ${icon} ${on ? 'on' : ''}`} onClick={onClick} aria-pressed={on} aria-label={count ? `${label}, ${count}` : label}>
      <Icon name={icon} size={27} filled={on} />
      <span aria-hidden="true">{text}</span>
    </button>
  )
}
