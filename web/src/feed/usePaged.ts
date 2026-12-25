import { useCallback, useEffect } from 'react'
import type { Page, Paper } from '../types'
import { problemOf, type Problem } from '../lib/api'
import { createStore, useStore, type Store } from '../lib/store'

export type Paged = {
  items: Paper[]
  cursor: string | null
  status: 'idle' | 'loading' | 'ready' | 'problem'
  problem: Problem | null
  index: number
  loadedAt: number
}

/** Lists stay in memory, so going back shows the same items at the same place. */
const lists = new Map<string, Store<Paged>>()
const MAX_LISTS = 20
const FRESH_MS = 10 * 60_000
const empty: Paged = { items: [], cursor: null, status: 'idle', problem: null, index: 0, loadedAt: 0 }

export const clearLists = () => lists.clear()

function listFor(key: string): Store<Paged> {
  let list = lists.get(key)
  if (!list) {
    list = createStore(empty)
    lists.set(key, list)
    if (lists.size > MAX_LISTS) lists.delete(lists.keys().next().value!)
  }
  return list
}

export function usePaged(key: string, load: (cursor: string | null) => Promise<Page<Paper>>) {
  const list = listFor(key)
  const state = useStore(list)

  const fetchPage = useCallback(
    async (cursor: string | null) => {
      if (list.get().status === 'loading') return
      list.set((s) => ({ ...s, status: 'loading', problem: null }))
      try {
        const page = await load(cursor)
        list.set((s) => {
          const old = cursor ? s.items : []
          const known = new Set(old.map((p) => p.id))
          const fresh = page.items.filter((p) => !known.has(p.id) && known.add(p.id))
          return { ...s, status: 'ready', items: [...old, ...fresh], cursor: page.next_cursor, loadedAt: Date.now(), index: cursor ? s.index : 0 }
        })
      } catch (error) {
        list.set((s) => ({ ...s, status: 'problem', problem: problemOf(error) }))
      }
    },
    // The key stands for everything the loader depends on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [list],
  )

  useEffect(() => {
    const { status, index, loadedAt } = list.get()
    if (status === 'idle' || (status === 'ready' && index === 0 && Date.now() - loadedAt > FRESH_MS)) void fetchPage(null)
  }, [list, fetchPage])

  const more = useCallback(() => {
    const { status, cursor } = list.get()
    if (status === 'ready' && cursor) void fetchPage(cursor)
  }, [list, fetchPage])

  const retry = useCallback(() => {
    const { items, cursor } = list.get()
    void fetchPage(items.length ? cursor : null)
  }, [list, fetchPage])

  const setIndex = useCallback((index: number) => list.set((s) => ({ ...s, index })), [list])
  return { ...state, more, retry, setIndex }
}
