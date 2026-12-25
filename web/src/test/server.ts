import { vi } from 'vitest'

export type Call = { method: string; path: string; body: unknown; headers: Record<string, string> }
type Answer = unknown | ((call: Call) => unknown)

/** Answers fetch from a table of routes. A number is sent as an error with that status, 'offline' as a lost connection. */
export function mockApi(routes: Record<string, Answer>) {
  const calls: Call[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const path = String(input)
    const call: Call = {
      method: init?.method ?? 'GET', path, body: typeof init?.body === 'string' ? JSON.parse(init.body) : undefined,
      headers: (init?.headers ?? {}) as Record<string, string>,
    }
    calls.push(call)
    const key = Object.keys(routes).filter((k) => path.startsWith(k)).sort((a, b) => b.length - a.length)[0]
    const route = key === undefined ? 404 : routes[key]
    const answer = typeof route === 'function' ? (route as (c: Call) => unknown)(call) : route
    if (answer === 'offline') throw new TypeError('Failed to fetch')
    if (typeof answer === 'number') return new Response(JSON.stringify({ error: { code: 'x', message: 'Because' } }), { status: answer })
    return new Response(typeof answer === 'string' ? answer : JSON.stringify(answer))
  })
  return { calls, routes, find: (path: string) => calls.filter((c) => c.path.startsWith(path)) }
}
