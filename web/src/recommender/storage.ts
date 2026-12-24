import { emptyProfile, POINTS, type Profile, type Signal } from './profile'

const KEY = 'scrollxiv.profile'
export const PROFILE_VERSION = 1

type Store = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>

/** Reads the profile. Data from another version, or broken data, starts a fresh one instead of failing. */
export function loadProfile(store: Store): Profile {
  try {
    const data = JSON.parse(store.getItem(KEY) ?? 'null') as { version?: number; signals?: unknown; seen?: unknown } | null
    if (data?.version !== PROFILE_VERSION || !Array.isArray(data.signals) || !Array.isArray(data.seen)) return emptyProfile()
    return {
      signals: data.signals.filter(isSignal),
      seen: data.seen.filter((id): id is string => typeof id === 'string'),
    }
  } catch {
    return emptyProfile()
  }
}

/** Returns false when the browser refuses to store it. */
export function saveProfile(store: Store, profile: Profile): boolean {
  const write = (p: Profile) => store.setItem(KEY, JSON.stringify({ version: PROFILE_VERSION, ...p }))
  try {
    write(profile)
    return true
  } catch {
    try {
      // Out of space: keep the newest half.
      const half = <T>(list: T[]) => list.slice(-Math.ceil(list.length / 2))
      write({ signals: half(profile.signals), seen: half(profile.seen) })
      return true
    } catch {
      return false
    }
  }
}

export function clearProfile(store: Store): void {
  try {
    store.removeItem(KEY)
  } catch {
    // Storage is blocked, so there is nothing to clear.
  }
}

function isSignal(value: unknown): value is Signal {
  const s = value as Partial<Signal> | null
  return (
    !!s &&
    typeof s.id === 'string' &&
    typeof s.kind === 'string' &&
    Object.hasOwn(POINTS, s.kind) &&
    typeof s.at === 'number' &&
    typeof s.title === 'string' &&
    Array.isArray(s.topics) &&
    (s.embedding === null || typeof s.embedding === 'string')
  )
}
