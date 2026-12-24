import { Hono } from 'hono'
import { requireToken } from './auth.ts'
import { cachedValue } from './cache.ts'
import type { App, Env } from './env.ts'
import { candidates, newFeed, videoFeed } from './feeds.ts'
import { getMedia, putMedia } from './files.ts'
import { ApiError, readJson } from './http.ts'
import { addToQueue, claimJob, failJob, heartbeat, listQueue } from './jobs.ts'
import { appFiles, DATA_POLICY, SECURITY_HEADERS, sharePage } from './pages.ts'
import { paperIn, savePapers } from './papers.ts'
import { refresh } from './refresh.ts'
import { search, suggest } from './search.ts'
import { TOPICS } from './topics.ts'
import { addVideo, approve, listReview, redoScene, reject } from './videos.ts'
import { addEvents, getPaper, getPapers, listReports, react, report, resolveReport } from './viewers.ts'
import { z } from 'zod'

const app = new Hono<App>()

// Old arXiv ids contain a slash (hep-th/9901001), which may arrive encoded or not.
const ID = ':id{(?:[a-zA-Z.-]+/[0-9]+(?:v[0-9]+)?|[^/]+)}'

app.use(async (c, next) => {
  await next()
  // Responses from other services have read-only headers, so make a copy.
  c.res = new Response(c.res.body, c.res)
  for (const [name, value] of Object.entries(SECURITY_HEADERS)) c.res.headers.set(name, value)
  if (!c.res.headers.has('Content-Security-Policy')) c.res.headers.set('Content-Security-Policy', DATA_POLICY)
})

app.onError((error, c) => {
  let known = error instanceof ApiError ? error : null
  if (!known) {
    console.error(error)
    known = /limit exceeded|too many requests queued|overloaded/i.test(error.message)
      ? new ApiError(503, 'over_limit', 'ScrollXiv has reached its free limit for now, please come back later')
      : new ApiError(500, 'internal', 'Something went wrong')
  }
  const headers: Record<string, string> = { 'Cache-Control': 'no-store' }
  if (known.status === 429) headers['Retry-After'] = '60'
  if (known.status === 401) headers['WWW-Authenticate'] = 'Bearer'
  return c.json({ error: { code: known.code, message: known.message } }, known.status, headers)
})

app.get('/api/health', async (c) => {
  const counts = await cachedValue(c.env, 'counts', () =>
    c.env.DB.prepare(
      `SELECT (SELECT count(*) FROM papers) AS papers, (SELECT count(*) FROM videos WHERE status = 'published') AS videos`,
    ).first<{ papers: number; videos: number }>(),
  )
  return c.json({ ok: true, ...counts })
})
app.get('/api/topics', (c) => {
  c.header('Cache-Control', 'public, max-age=3600')
  return c.json({ items: TOPICS, next_cursor: null })
})
app.get('/api/feed/new', newFeed)
app.get('/api/feed/videos', videoFeed)
app.get('/api/feed/candidates', candidates)
app.get('/api/search', search)
app.get('/api/suggest', suggest)
app.get('/api/papers', getPapers)
app.post(`/api/papers/${ID}/react`, react)
app.post(`/api/papers/${ID}/report`, report)
app.get(`/api/papers/${ID}`, getPaper)
app.post('/api/events', addEvents)
app.get('/media/:key', getMedia) // also answers HEAD
app.get(`/abs/${ID}`, sharePage)

app.use('/api/admin/*', requireToken('ADMIN_TOKEN'))
app.get('/api/admin/review', listReview)
app.post('/api/admin/videos/:id/approve', approve)
app.post('/api/admin/videos/:id/reject', reject)
app.post('/api/admin/videos/:id/scenes/:scene/redo', redoScene)
app.get('/api/admin/queue', listQueue)
app.post('/api/admin/queue', addToQueue)
app.get('/api/admin/reports', listReports)
app.post('/api/admin/reports/:id/resolve', resolveReport)

app.use('/api/worker/*', requireToken('WORKER_TOKEN'))
app.post('/api/worker/papers', async (c) => {
  const { papers } = await readJson(c, z.object({ papers: z.array(paperIn).min(1).max(50) }), 1.5e6)
  await savePapers(c.env.DB, papers)
  return c.json({ saved: papers.length })
})
app.post('/api/worker/refresh', async (c) => c.json({ ok: true, ...(await refresh(c.env)) }))
app.post('/api/worker/jobs/claim', claimJob)
app.post('/api/worker/jobs/:id/heartbeat', heartbeat)
app.post('/api/worker/jobs/:id/fail', failJob)
app.put('/api/worker/media/:key', putMedia)
app.post('/api/worker/videos', addVideo)

const noRoute = () => {
  throw new ApiError(404, 'not_found', 'There is nothing at this address')
}
app.all('/api/*', noRoute)
app.all('/media/*', noRoute)
app.all('*', appFiles)

export { app }
export default {
  fetch: app.fetch,
  async scheduled(_controller, env, ctx) {
    ctx.waitUntil(refresh(env))
  },
} satisfies ExportedHandler<Env>
