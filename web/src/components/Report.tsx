import { useState, type FormEvent } from 'react'
import type { Paper, ReportReason } from '../types'
import { api, problemOf } from '../lib/api'
import { showToast } from '../lib/state'
import { Dialog } from './Dialog'

const REASONS: { id: ReportReason; label: string }[] = [
  { id: 'wrong', label: 'It says something wrong about the paper' },
  { id: 'unreadable', label: 'Text or pictures are hard to read' },
  { id: 'copyright', label: 'I am an author, or own the rights, and want it removed' },
  { id: 'other', label: 'Something else' },
]

export function ReportDialog({ paper, onClose }: { paper: Paper; onClose: () => void }) {
  const [reason, setReason] = useState<ReportReason | null>(null)
  const [details, setDetails] = useState('')
  const [state, setState] = useState<'idle' | 'sending' | 'offline' | 'failed'>('idle')

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!reason) return
    setState('sending')
    try {
      await api.report(paper.id, reason, details.trim())
      showToast('Thank you. A person will look at it')
      onClose()
    } catch (error) {
      setState(problemOf(error) === 'offline' ? 'offline' : 'failed')
    }
  }

  return (
    <Dialog title="Report a problem" onClose={onClose}>
      <form onSubmit={submit} className="stack">
        <fieldset className="choices">
          <legend>What is wrong?</legend>
          {REASONS.map(({ id, label }) => (
            <label key={id}><input type="radio" name="reason" checked={reason === id} onChange={() => setReason(id)} /> {label}</label>
          ))}
        </fieldset>
        <label className="field">
          Details, if you like
          <textarea rows={3} maxLength={1000} value={details} onChange={(e) => setDetails(e.target.value)} placeholder="For example: at 0:24 it says 40%, the paper says 14%" />
        </label>
        {state === 'offline' && <p role="alert" className="error">You are offline. Try again when you are connected.</p>}
        {state === 'failed' && <p role="alert" className="error">That did not send. Please try again in a moment.</p>}
        <button type="submit" className="button primary" disabled={!reason || state === 'sending'}>{state === 'sending' ? 'Sending' : 'Send report'}</button>
      </form>
    </Dialog>
  )
}
