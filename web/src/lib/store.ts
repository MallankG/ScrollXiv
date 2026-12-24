import { useSyncExternalStore } from 'react'

export type Store<T> = {
  get: () => T
  set: (next: T | ((old: T) => T)) => void
  subscribe: (listener: () => void) => () => void
}

export function createStore<T>(initial: T, onChange?: (value: T) => void): Store<T> {
  let value = initial
  const listeners = new Set<() => void>()
  return {
    get: () => value,
    set(next) {
      const updated = typeof next === 'function' ? (next as (old: T) => T)(value) : next
      if (Object.is(updated, value)) return
      value = updated
      onChange?.(value)
      for (const listener of listeners) listener()
    },
    subscribe(listener) {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
  }
}

export const useStore = <T>(store: Store<T>): T => useSyncExternalStore(store.subscribe, store.get)

/** A store kept in localStorage. Unknown versions and broken data fall back to the defaults. */
export function createSavedStore<T extends object>(key: string, version: number, defaults: T): Store<T> & { reload: () => void } {
  const read = (): T => {
    try {
      const data = JSON.parse(localStorage.getItem(key) ?? 'null') as { version?: number; value?: Partial<T> } | null
      if (data?.version === version && data.value && typeof data.value === 'object') return { ...defaults, ...data.value }
    } catch {
      // Blocked or broken storage: use the defaults.
    }
    return defaults
  }
  const store = createStore<T>(read(), (value) => {
    try {
      localStorage.setItem(key, JSON.stringify({ version, value }))
    } catch {
      window.dispatchEvent(new Event('scrollxiv:storage-full'))
    }
  })
  const reload = () => store.set(read())
  // Another tab changed it.
  window.addEventListener('storage', (event) => {
    if (event.key === key) reload()
  })
  return { ...store, reload }
}
