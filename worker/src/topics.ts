import topics from '../../shared/topics.json' with { type: 'json' }

export const TOPICS: { id: string; label: string }[] = topics.map(({ id, label }) => ({ id, label }))
export const TOPIC_IDS = TOPICS.map((t) => t.id)

export const topicLabel = (id: string) => TOPICS.find((t) => t.id === id)?.label ?? id

// Keywords match from the start of a word with any ending, so "tokeniz" finds "tokenization".
const patterns = topics.map((t) => ({
  id: t.id,
  words: t.keywords.map((k) => new RegExp(`(?<![a-z0-9])${k.replace(/[^a-z0-9 ]/g, '\\$&')}`, 'gi')),
}))

/** Up to three topics by keyword, the main one first. The daily job replaces these with better ones. */
export function topicsFor(title: string, abstract: string): string[] {
  const scored = patterns
    .map(({ id, words }) => {
      let score = 0
      for (const word of words) {
        if (title.search(word) >= 0) score += 3
        score += Math.min(abstract.match(word)?.length ?? 0, 3)
      }
      return { id, score }
    })
    .filter((t) => t.score > 0)
    .sort((a, b) => b.score - a.score)
  // One passing mention is weak evidence, so it only counts when there is nothing better.
  const clear = scored.filter((t) => t.score > 1)
  return (clear.length ? clear.slice(0, 3) : scored.slice(0, 1)).map((t) => t.id)
}
