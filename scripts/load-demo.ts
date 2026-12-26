/**
 * Puts the videos in demo/ on a site, local or real.
 *   SCROLLXIV_API=https://... WORKER_TOKEN=... ADMIN_TOKEN=... node scripts/load-demo.ts
 * Without ADMIN_TOKEN the videos wait on the review page. Running it twice adds nothing.
 */
import { createHash } from 'node:crypto'
import { readdirSync, readFileSync } from 'node:fs'
import { basename, extname } from 'node:path'

const { SCROLLXIV_API: api = 'http://localhost:8787', WORKER_TOKEN: worker, ADMIN_TOKEN: admin } = process.env
if (!worker) throw new Error('Set WORKER_TOKEN first.')
const demo = new URL('../demo/', import.meta.url)
const types: Record<string, string> = { '.mp4': 'video/mp4', '.jpg': 'image/jpeg', '.vtt': 'text/vtt' }

async function call(method: string, path: string, token: string, body: unknown, type = 'application/json') {
  const response = await fetch(new URL(path, api), {
    method,
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': type },
    body: Buffer.isBuffer(body) ? new Uint8Array(body) : JSON.stringify(body),
  })
  if (!response.ok) throw new Error(`${method} ${path} answered ${response.status}: ${await response.text()}`)
  return (await response.json()) as any
}

// The Videos tab shows the newest first, so the most popular papers go last.
const folders = readdirSync(demo, { withFileTypes: true })
  .filter((entry) => entry.isDirectory())
  .map(({ name }) => ({ name, paper: JSON.parse(readFileSync(new URL(`${name}/paper.json`, demo), 'utf8')) }))
  .sort((a, b) => a.paper.votes - b.paper.votes)
for (const { name, paper } of folders) {
  const read = (file: string) => readFileSync(new URL(`${name}/${file}`, demo))
  const { storyboard, result, model, prompt_version } = JSON.parse(read('video.json').toString())
  await call('POST', '/api/worker/papers', worker, { papers: [paper] })

  const keys: Record<string, string> = {}
  for (const kind of ['video', 'thumbnail', 'captions']) {
    const file = basename(result[kind])
    const bytes = read(file)
    const key = createHash('sha256').update(bytes).digest('hex').slice(0, 32) + extname(file)
    await call('PUT', `/api/worker/media/${key}`, worker, bytes, types[extname(file)])
    keys[`${kind}_key`] = key
  }
  for (const entry of result.timeline) for (const source of entry.sources) source.text = source.text.slice(0, 300)
  const video = await call('POST', '/api/worker/videos', worker, {
    ...keys, paper_id: paper.id, title: storyboard.title, takeaway: storyboard.takeaway,
    duration: result.duration, width: result.width, height: result.height,
    storyboard, timeline: result.timeline, scenes: result.scenes, model, prompt_version,
  })
  if (admin && video.status === 'needs_review') await call('POST', `/api/admin/videos/${video.id}/approve`, admin, {})
  console.log(`${paper.id}: ${storyboard.title}`)
}
await call('POST', '/api/worker/refresh', worker, {})
console.log(`Loaded ${folders.length} demo videos into ${api}`)
