/**
 * Sends seed/papers.json to a running worker through the machine API.
 *   npm run seed -- https://scrollxiv.<you>.workers.dev <WORKER_TOKEN>
 * The token can also come from the environment variable WORKER_TOKEN, which keeps it out of your shell history.
 */
import { readFileSync } from 'node:fs'

const BATCH = 25
const [api = process.env.SCROLLXIV_API, token = process.env.WORKER_TOKEN] = process.argv.slice(2)
if (!api || !token) {
  console.error('Usage: npm run seed -- <api url> <worker token>')
  process.exit(1)
}

async function post(path: string, body: unknown) {
  const response = await fetch(new URL(path, api), {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).catch((error) => {
    throw new Error(`Could not reach ${api}. Is the worker running? (${error.cause?.code ?? error.message})`)
  })
  if (!response.ok) throw new Error(`${path} answered ${response.status}: ${await response.text()}`)
  return response.json()
}

try {
  const { papers } = JSON.parse(readFileSync(new URL('../seed/papers.json', import.meta.url), 'utf8')) as { papers: { embedding?: string }[] }
  // The embeddings in the file are stand-ins for trying things out, so a real site does not get them.
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(new URL(api).hostname)
  if (!local) for (const paper of papers) delete paper.embedding
  for (let at = 0; at < papers.length; at += BATCH) await post('/api/worker/papers', { papers: papers.slice(at, at + BATCH) })
  await post('/api/worker/refresh', {})
  console.log(`Sent ${papers.length} papers to ${api}`)
} catch (error) {
  console.error((error as Error).message)
  process.exit(1)
}
