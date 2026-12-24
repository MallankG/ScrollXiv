export type Cue = { start: number; end: number; text: string }

const time = (text: string): number => {
  const match = /^(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})$/.exec(text)
  if (!match) return NaN
  return Number(match[1] ?? 0) * 3600 + Number(match[2]) * 60 + Number(match[3]) + Number(match[4]) / 1000
}

const ENTITIES: Record<string, string> = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&nbsp;': ' ', '&lrm;': '', '&rlm;': '' }

/** Reads WebVTT into plain text cues. We draw captions ourselves so they never sit under the buttons. */
export function parseVtt(source: string): Cue[] {
  const cues: Cue[] = []
  for (const block of source.replace(/\r\n?/g, '\n').replace(/^\uFEFF/, '').split(/\n{2,}/)) {
    const lines = block.split('\n')
    const at = lines.findIndex((line) => line.includes('-->'))
    if (at < 0) continue
    const [from, rest] = lines[at]!.split('-->')
    const start = time(from!.trim())
    const end = time(rest!.trim().split(/\s/)[0]!)
    const text = lines
      .slice(at + 1)
      .join(' ')
      .replace(/<[^>]*>/g, '')
      .replace(/&(amp|lt|gt|nbsp|lrm|rlm);/g, (entity) => ENTITIES[entity]!)
      .replace(/\s+/g, ' ')
      .trim()
    if (end > start && text) cues.push({ start, end, text })
  }
  return cues.sort((a, b) => a.start - b.start)
}

export const cueAt = (cues: Cue[], t: number): Cue | null => cues.find((c) => t >= c.start && t < c.end) ?? null
