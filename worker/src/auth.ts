import type { Context, MiddlewareHandler } from 'hono'
import type { App, Env } from './env.ts'
import { ApiError } from './http.ts'

const bytes = (text: string) => new TextEncoder().encode(text)

/** Compares hashes, so neither the length nor the content of the secret leaks through timing. */
async function sameSecret(given: string, expected: string): Promise<boolean> {
  const [a, b] = await Promise.all([
    crypto.subtle.digest('SHA-256', bytes(given)),
    crypto.subtle.digest('SHA-256', bytes(expected)),
  ])
  return crypto.subtle.timingSafeEqual(a, b)
}

export function requireToken(name: 'ADMIN_TOKEN' | 'WORKER_TOKEN'): MiddlewareHandler<App> {
  return async (c, next) => {
    const expected = c.env[name]
    const given = /^Bearer (.+)$/.exec(c.req.header('authorization') ?? '')?.[1] ?? ''
    // An unset secret must lock the door, not open it.
    if (!expected || !given || !(await sameSecret(given, expected))) {
      await limit(c.env.RATE_STRICT, `auth:${address(c)}`)
      throw new ApiError(401, 'unauthorized', 'A valid token is required')
    }
    c.header('Cache-Control', 'no-store')
    await next()
  }
}

export async function hashDevice(env: Env, device: string): Promise<string> {
  if (!env.DEVICE_SALT) throw new Error('DEVICE_SALT is not set')
  const key = await crypto.subtle.importKey('raw', bytes(env.DEVICE_SALT), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign'])
  const digest = await crypto.subtle.sign('HMAC', key, bytes(device.toLowerCase()))
  return [...new Uint8Array(digest).slice(0, 16)].map((b) => b.toString(16).padStart(2, '0')).join('')
}

/** The caller's network address. One home or phone owns a whole IPv6 /64, so only that part counts. */
export function address(c: Context<App>): string {
  const ip = c.req.header('cf-connecting-ip') ?? 'local'
  if (!ip.includes(':')) return ip
  const [head = '', tail] = ip.split('::')
  const groups = head.split(':').filter(Boolean)
  if (tail !== undefined) {
    const end = tail.split(':').filter(Boolean)
    while (groups.length + end.length < 8) groups.push('0')
    groups.push(...end)
  }
  return groups.slice(0, 4).join(':')
}

export async function allowed(limiter: RateLimit, key: string): Promise<boolean> {
  try {
    return (await limiter.limit({ key })).success
  } catch (error) {
    console.error('Rate limiter failed, letting the request through', error)
    return true
  }
}

export async function limit(limiter: RateLimit, key: string): Promise<void> {
  if (!(await allowed(limiter, key))) throw new ApiError(429, 'too_many_requests', 'Too many requests, try again in a minute')
}
