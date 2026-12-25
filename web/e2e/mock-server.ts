import { createServer, type ServerResponse } from 'node:http'
import { existsSync, readFileSync } from 'node:fs'
import { extname, join, normalize } from 'node:path'
import { candidates, detail, papers, review } from './data.ts'

/** Serves web/dist and a made-up API that follows docs/CONTRACTS.md. It keeps no state between requests. */
const PORT = Number(process.env.PORT ?? 4317)
const dist = join(import.meta.dirname, '../dist')
const fixtures = join(import.meta.dirname, 'fixtures')
const TYPES: Record<string, string> = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png',
  '.woff2': 'font/woff2', '.webmanifest': 'application/manifest+json', '.mp4': 'video/mp4', '.jpg': 'image/jpeg', '.vtt': 'text/vtt',
}
export const ADMIN_TOKEN = 'test-token'

const json = (res: ServerResponse, body: unknown, status = 200) => {
  res.writeHead(status, { 'Content-Type': 'application/json' })
  res.end(JSON.stringify(body))
}
const fail = (res: ServerResponse, status: number, code: string) => json(res, { error: { code, message: code.replaceAll('_', ' ') } }, status)
const page = <T,>(items: T[], cursor: string | null, size = 20) => {
  const from = Number(cursor ?? 0)
  return { items: items.slice(from, from + size), next_cursor: from + size < items.length ? String(from + size) : null }
}

createServer((req, res) => {
  const url = new URL(req.url!, `http://localhost:${PORT}`)
  const path = decodeURIComponent(url.pathname)
  const q = url.searchParams
  // The same policy the worker sends, so a page that breaks it fails here too.
  res.setHeader('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; object-src 'none'")

  if (path.startsWith('/media/')) {
    const file = readFileSync(join(fixtures, `clip${extname(path)}`))
    const headers = { 'Content-Type': TYPES[extname(path)]!, 'Accept-Ranges': 'bytes', 'Cache-Control': 'public, max-age=31536000, immutable' }
    const range = /^bytes=(\d+)-(\d*)$/.exec(req.headers.range ?? '')
    if (!range) return void res.writeHead(200, { ...headers, 'Content-Length': file.length }).end(file)
    const start = Number(range[1])
    const end = range[2] ? Math.min(Number(range[2]), file.length - 1) : file.length - 1
    return void res.writeHead(206, { ...headers, 'Content-Length': end - start + 1, 'Content-Range': `bytes ${start}-${end}/${file.length}` }).end(file.subarray(start, end + 1))
  }

  if (path.startsWith('/api/admin/')) {
    if (req.headers.authorization !== `Bearer ${ADMIN_TOKEN}`) return fail(res, 401, 'unauthorized')
    if (req.method === 'POST') return json(res, { ok: true }, 201)
    if (path.endsWith('/review')) return json(res, { items: [review], next_cursor: null })
    if (path.endsWith('/queue')) {
      const job = { kind: 'make_video', priority: 3.4, attempts: 1, run_after: null, locked_by: null, error: null, updated_at: new Date().toISOString() }
      return json(res, { items: [
        { ...job, id: 'j1', paper_id: papers[1]!.id, paper_title: papers[1]!.title, status: 'running' },
        { ...job, id: 'j2', paper_id: papers[2]!.id, paper_title: papers[2]!.title, status: 'queued', attempts: 0 },
        { ...job, id: 'j3', paper_id: papers[3]!.id, paper_title: papers[3]!.title, status: 'failed', attempts: 3, error: 'The layout check failed for scene 4' },
      ], next_cursor: null })
    }
    return json(res, { items: [{ id: 7, paper_id: papers[0]!.id, paper_title: papers[0]!.title, reason: 'wrong', details: 'It says 40%, the paper says 14%', created_at: new Date().toISOString(), resolved_at: null }], next_cursor: null })
  }

  if (path === '/api/health') return json(res, { ok: true, papers: papers.length, videos: 3 })
  if (path === '/api/feed/candidates') return json(res, { generated_at: new Date().toISOString(), dim: 384, items: candidates })
  if (path === '/api/feed/new') return json(res, page(q.get('tab') === 'rising' ? papers.toReversed() : papers, q.get('cursor')))
  if (path === '/api/feed/videos') return json(res, page(papers.filter((p) => p.video), q.get('cursor')))
  if (path === '/api/papers') return json(res, { items: papers.filter((p) => q.get('ids')!.split(',').includes(p.id)), next_cursor: null })
  if (path === '/api/suggest') {
    const text = q.get('q')!.toLowerCase()
    return json(res, { items: papers.filter((p) => p.title.toLowerCase().includes(text)).slice(0, 8).map(({ id, title }) => ({ id, title })) })
  }
  if (path === '/api/search') {
    const text = (q.get('q') ?? '').toLowerCase()
    const found = papers.filter((p) =>
      `${p.title} ${p.summary}`.toLowerCase().includes(text) && (!q.get('topic') || p.topics.includes(q.get('topic')!)) &&
      (!q.get('has_video') || p.video) && (!q.get('has_code') || p.code_url) && (!q.get('since') || p.published_at >= q.get('since')!))
    if (q.get('sort') === 'new') found.sort((a, b) => b.published_at.localeCompare(a.published_at))
    return json(res, { ...page(found, q.get('cursor')), source: 'index' })
  }
  if (path === '/api/events') return json(res, { ok: true }, 202)
  const one = /^\/api\/papers\/(.+?)(\/react|\/report)?$/.exec(path)
  if (one) {
    const paper = papers.find((p) => p.id === one[1])
    if (!paper) return fail(res, 404, 'not_found')
    if (one[2] === '/react') return json(res, { likes: paper.likes + 1, saves: paper.saves + 1, requests: paper.requests + 1 })
    if (one[2]) return json(res, { ok: true }, 201)
    return json(res, detail(paper))
  }
  if (path.startsWith('/api/')) return fail(res, 404, 'not_found')

  const file = join(dist, normalize(path))
  const found = path !== '/' && file.startsWith(dist) && existsSync(file) ? file : join(dist, 'index.html')
  res.writeHead(200, { 'Content-Type': TYPES[extname(found)] ?? 'application/octet-stream' })
  res.end(readFileSync(found))
}).listen(PORT, () => console.log(`Test app on http://localhost:${PORT}`))
