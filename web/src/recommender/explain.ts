import type { FeedItem } from './feed'
import type { SignalKind } from './profile'
import { WEIGHTS } from './score'

const DID: Record<SignalKind, string> = {
  save: 'you saved',
  finish: 'you watched',
  like: 'you liked',
  open_paper: 'you opened',
  half: 'you watched most of',
  skip: 'you skipped',
  not_interested: 'you turned down',
}

export type Explanation = { short: string; reasons: string[] }

/** Says in plain words why an item is in the feed. The strongest reason comes first. */
export function explain({ paper, surprise, scored }: FeedItem, topicLabel: (id: string) => string): Explanation {
  const { parts, like, followed } = scored
  const reasons: { text: string; size: number }[] = []
  if (surprise) reasons.push({ text: 'A surprise from outside your usual topics', size: 9 })
  if (like) reasons.push({ text: `Similar to “${like.title}”, which ${DID[like.kind]}`, size: WEIGHTS.match * parts.match + 0.1 })
  if (followed !== undefined) reasons.push({ text: `You follow ${topicLabel(followed)}`, size: 0.35 })
  if (parts.popularity >= 0.7) {
    reasons.push({ text: paper.reason ? `Getting attention: ${paper.reason}` : 'Getting attention right now', size: WEIGHTS.popularity * parts.popularity })
  }
  if (parts.freshness >= 0.6) reasons.push({ text: 'New in the last few days', size: WEIGHTS.freshness * parts.freshness })
  if (parts.quality >= 0.7) reasons.push({ text: 'Most people watch it to the end', size: WEIGHTS.quality * parts.quality })
  if (!reasons.length) reasons.push({ text: 'Added to keep your feed varied', size: 0 })
  reasons.sort((a, b) => b.size - a.size)
  return { short: reasons[0]!.text, reasons: reasons.map((r) => r.text) }
}
