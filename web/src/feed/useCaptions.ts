import { useEffect, useState } from 'react'
import { parseVtt, type Cue } from '../lib/vtt'

const cache = new Map<string, Promise<Cue[]>>()

function load(url: string): Promise<Cue[]> {
  let cues = cache.get(url)
  if (!cues) {
    cues = fetch(url).then(async (r) => {
      if (!r.ok) throw new Error(`Captions: ${r.status}`)
      return parseVtt(await r.text())
    })
    cues.catch(() => cache.delete(url))
    cache.set(url, cues)
  }
  return cues
}

export function useCaptions(url: string, enabled: boolean): Cue[] {
  const [cues, setCues] = useState<Cue[]>([])
  useEffect(() => {
    if (!enabled) return
    let current = true
    load(url).then((c) => current && setCues(c), () => {})
    return () => {
      current = false
    }
  }, [url, enabled])
  return cues
}
