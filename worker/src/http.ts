import type { Context } from 'hono'
import { z } from 'zod'
import type { App } from './env.ts'

export type Status = 400 | 401 | 404 | 409 | 411 | 413 | 429 | 500 | 503 | 507

export class ApiError extends Error {
  readonly status: Status
  readonly code: string
  constructor(status: Status, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

export const notFound = (what: string) => new ApiError(404, 'not_found', `${what} not found`)

export function check<T extends z.ZodType>(schema: T, value: unknown): z.output<T> {
  const result = schema.safeParse(value)
  if (result.success) return result.data
  const issue = result.error.issues[0]
  const where = issue?.path.join('.')
  throw new ApiError(400, 'bad_request', `${where ? `${where}: ` : ''}${issue?.message ?? 'invalid input'}`)
}

/** Reads a JSON body, giving up as soon as it is larger than allowed. */
export async function readJson<T extends z.ZodType>(c: Context<App>, schema: T, maxBytes: number): Promise<z.output<T>> {
  const tooBig = new ApiError(413, 'too_large', `The body must be at most ${maxBytes} bytes`)
  if (Number(c.req.header('content-length') ?? 0) > maxBytes) throw tooBig
  const decoder = new TextDecoder()
  let text = ''
  let size = 0
  for await (const chunk of c.req.raw.body ?? []) {
    size += chunk.byteLength
    if (size > maxBytes) throw tooBig
    text += decoder.decode(chunk, { stream: true })
  }
  text += decoder.decode()
  let body: unknown
  try {
    body = JSON.parse(text)
  } catch {
    throw new ApiError(400, 'bad_json', 'The body is not valid JSON')
  }
  return check(schema, body)
}

export function encodeCursor(value: unknown): string {
  return btoa(JSON.stringify(value)).replaceAll('+', '-').replaceAll('/', '_').replaceAll('=', '')
}

export function decodeCursor<T extends z.ZodType>(cursor: string | undefined, schema: T): z.output<T> | null {
  if (!cursor) return null
  try {
    return schema.parse(JSON.parse(atob(cursor.replaceAll('-', '+').replaceAll('_', '/'))))
  } catch {
    throw new ApiError(400, 'bad_cursor', 'The cursor is not valid')
  }
}

/** Current time (plus an offset) in the format the database uses. */
export function isoTime(offsetSeconds = 0): string {
  return toIso(new Date(Date.now() + offsetSeconds * 1000))
}

export function toIso(date: Date): string {
  return date.toISOString().replace(/\.\d+Z$/, 'Z')
}

export const dateOnly = z.iso.date()
