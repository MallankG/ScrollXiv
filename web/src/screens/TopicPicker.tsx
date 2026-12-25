import { useState } from 'react'
import { Figure } from '../figures/Figure'
import { topics } from '../lib/topics'

const ENOUGH = 3

export function TopicGrid({ picked, onChange }: { picked: string[]; onChange: (topics: string[]) => void }) {
  return (
    <div className="topic-grid" role="group" aria-label="Topics">
      {topics.map(({ id, label }) => {
        const on = picked.includes(id)
        return (
          <button key={id} type="button" aria-pressed={on} onClick={() => onChange(on ? picked.filter((t) => t !== id) : [...picked, id])}>
            <Figure topic={id} seed={id} />
            <span>{label}</span>
          </button>
        )
      })}
    </div>
  )
}

export function TopicPicker({ onDone }: { onDone: (topics: string[]) => void }) {
  const [picked, setPicked] = useState<string[]>([])
  const missing = ENOUGH - picked.length
  return (
    <div className="picker">
      <div className="picker-body">
        <h1>What do you want to keep up with?</h1>
        <p>Pick three or more. Your feed learns from there, on this device.</p>
        <TopicGrid picked={picked} onChange={setPicked} />
      </div>
      <div className="picker-foot">
        <button type="button" className="button" onClick={() => onDone(picked)}>Skip</button>
        <button type="button" className="button primary" disabled={missing > 0} onClick={() => onDone(picked)}>
          {missing > 0 ? `Pick ${missing} more` : 'Start scrolling'}
        </button>
      </div>
    </div>
  )
}
