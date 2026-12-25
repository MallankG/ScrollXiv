import type { Env } from './env.ts'

const TTL_MS = 10 * 60 * 1000
export const CANDIDATES_KEY = 'feeds/candidates.json'

/** Keeps a small computed value in the database for ten minutes, or until `dropCaches`. */
export async function cachedValue<T>(env: Env, name: string, build: () => Promise<T>): Promise<T> {
  const key = `cache:${name}`
  const row = await env.DB.prepare('SELECT value FROM settings WHERE key = ?').bind(key).first<{ value: string }>()
  if (row) {
    const { at, value } = JSON.parse(row.value) as { at: number; value: T }
    if (Date.now() - at < TTL_MS) return value
  }
  const value = await build()
  await env.DB.prepare('INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)')
    .bind(key, JSON.stringify({ at: Date.now(), value }))
    .run()
  return value
}

export const isFresh = (at: Date) => Date.now() - at.getTime() < TTL_MS

export async function dropCaches(env: Env): Promise<void> {
  await Promise.all([
    env.DB.prepare(`DELETE FROM settings WHERE key LIKE 'cache:%'`).run(),
    env.MEDIA.delete(CANDIDATES_KEY),
  ])
}
