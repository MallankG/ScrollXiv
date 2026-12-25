import { useEffect } from 'react'
import { toast } from '../lib/state'
import { useStore } from '../lib/store'

export function Toaster() {
  const current = useStore(toast)
  useEffect(() => {
    if (!current) return
    const timer = setTimeout(() => toast.set((t) => (t?.id === current.id ? null : t)), current.action ? 6000 : 3500)
    return () => clearTimeout(timer)
  }, [current])
  return (
    <div className="toaster" role="status">
      {current && (
        <div className="toast" key={current.id}>
          <span>{current.text}</span>
          {current.action && (
            <button type="button" onClick={() => { current.action!.run(); toast.set(null) }}>{current.action.label}</button>
          )}
        </div>
      )}
    </div>
  )
}
