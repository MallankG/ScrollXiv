import { useSyncExternalStore } from 'react'
import { prefs } from './state'
import { useStore } from './store'

type Connection = EventTarget & { saveData?: boolean; effectiveType?: string }
const connection = () => (navigator as Navigator & { connection?: Connection }).connection

function listenAll(targets: (EventTarget | undefined)[], types: string[]) {
  return (listener: () => void) => {
    for (const target of targets) for (const type of types) target?.addEventListener(type, listener)
    return () => {
      for (const target of targets) for (const type of types) target?.removeEventListener(type, listener)
    }
  }
}

const online = listenAll([window], ['online', 'offline'])
export const useOnline = () => useSyncExternalStore(online, () => navigator.onLine)

const network = listenAll([connection()], ['change'])
const slow = () => !!connection()?.saveData || /(^|-)2g$/.test(connection()?.effectiveType ?? '')
/** True on slow connections, in the browser's data-saver mode, or when chosen in Settings. */
export const useDataSaver = () => {
  const automatic = useSyncExternalStore(network, slow)
  return useStore(prefs).dataSaver || automatic
}

function useMedia(query: string): boolean {
  return useSyncExternalStore(
    (listener) => {
      const media = window.matchMedia(query)
      media.addEventListener('change', listener)
      return () => media.removeEventListener('change', listener)
    },
    () => window.matchMedia(query).matches,
  )
}
export const useReducedMotion = () => useMedia('(prefers-reduced-motion: reduce)')
export const WIDE = '(min-width: 1100px)'
export const useWide = () => useMedia(WIDE)
