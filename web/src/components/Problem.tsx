import type { ReactNode } from 'react'
import type { Problem } from '../lib/api'
import { link } from '../lib/router'
import { Figure } from '../figures/Figure'

const TEXT: Record<Problem, { title: string; body: string }> = {
  offline: { title: 'You are offline', body: 'Papers you saved still work. The feed comes back when your connection does.' },
  busy: { title: 'ScrollXiv is busy right now', body: 'It runs on free services with a daily limit, and today was popular. Saved papers still work. Please try again a little later.' },
  not_found: { title: 'We could not find that', body: 'The link may be wrong, or the paper may be too new.' },
  unauthorized: { title: 'You need access for this', body: 'Check the token and try again.' },
  invalid: { title: 'That request did not work', body: 'Try different words or fewer filters.' },
  failed: { title: 'Something went wrong on our side', body: 'Please try again. Saved papers still work.' },
}

type Props = { problem: Problem; onRetry?: () => void; children?: ReactNode }

export function ProblemPanel({ problem, onRetry, children }: Props) {
  return (
    <Message topic={problem === 'busy' ? 'efficiency' : 'safety'} title={TEXT[problem].title} body={TEXT[problem].body} alert>
      {onRetry && <button type="button" className="button primary" onClick={onRetry}>Try again</button>}
      {children}
      <a className="button" {...link('/saved')}>Open Saved</a>
    </Message>
  )
}

type MessageProps = { title: string; body?: string; topic?: string; children?: ReactNode; alert?: boolean }

export function Message({ title, body, topic = 'theory', children, alert }: MessageProps) {
  return (
    <div className="message" role={alert ? 'alert' : undefined}>
      <Figure topic={topic} seed={title} />
      <h2>{title}</h2>
      {body && <p>{body}</p>}
      {children && <div className="buttons">{children}</div>}
    </div>
  )
}

export const Loading = ({ label = 'Loading papers' }: { label?: string }) => (
  <div className="message loading" role="status">
    <Figure topic="theory" seed="loading" />
    <p>{label}</p>
  </div>
)
