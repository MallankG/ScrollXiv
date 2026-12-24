const KEY = 'scrollxiv.device'
let fallback: string | null = null

/** A random id for this browser. The server keeps only a salted hash, to count one like per device. */
export function device(): string {
  try {
    const stored = localStorage.getItem(KEY)
    if (stored) return stored
    const created = uuid()
    localStorage.setItem(KEY, created)
    return created
  } catch {
    return (fallback ??= uuid())
  }
}

function uuid(): string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID()
  // randomUUID needs https; this covers testing on a phone over plain http.
  const b = crypto.getRandomValues(new Uint8Array(16))
  b[6] = (b[6]! & 0x0f) | 0x40
  b[8] = (b[8]! & 0x3f) | 0x80
  const hex = [...b].map((x) => x.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}
