import list from '../../../shared/topics.json'

export type Topic = { id: string; label: string }
export const topics: Topic[] = list.map(({ id, label }) => ({ id, label }))
const labels = new Map(topics.map((t) => [t.id, t.label]))
export const topicLabel = (id: string): string => labels.get(id) ?? id.replaceAll('-', ' ')
