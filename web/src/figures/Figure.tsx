import { memo, type CSSProperties, type ReactNode } from 'react'
import { drawings, type Rnd } from './drawings'

/** Same text, same numbers, so a paper always gets the same drawing. */
export function seeded(text: string): Rnd {
  let h = 1779033703 ^ text.length
  for (const char of text) h = Math.imul(h ^ char.charCodeAt(0), 3432918353) ^ (h >>> 13)
  return () => {
    h = (h + 0x6d2b79f5) | 0
    let t = Math.imul(h ^ (h >>> 15), 1 | h)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 2 ** 32
  }
}

type Props = { topic: string | undefined; seed: string; className?: string; style?: CSSProperties }

/** A decorative drawing of the paper's topic. It says nothing about the paper's results, so it is hidden from screen readers. */
export const Figure = memo(function Figure({ topic, seed, className = '', style }: Props) {
  const draw: (rnd: Rnd) => ReactNode = (topic && drawings[topic]) || drawings['theory']!
  return (
    <svg viewBox="0 0 400 300" className={`figure ${className}`} style={style} aria-hidden="true" focusable="false">
      {draw(seeded(seed))}
    </svg>
  )
})
