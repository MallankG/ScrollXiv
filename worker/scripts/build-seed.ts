/**
 * Turns saved replies of https://huggingface.co/api/daily_papers into seed/papers.json.
 *   node scripts/build-seed.ts trending.json newest.json
 * The embeddings are STAND-INS made from hashed words. They let you try the app, but they are not the real model:
 * the daily job overwrites them. Do not mix them with real ones when judging recommendations.
 */
import { readFileSync, writeFileSync } from 'node:fs'
import { toPaperIn } from '../src/huggingface.ts'
import { topicsFor } from '../src/topics.ts'

const COUNT = 60
const SIZE = 384

type Entry = { paper: Parameters<typeof toPaperIn>[0]; numComments?: number }

function hash(text: string): number {
  let value = 2166136261
  for (const char of text) value = Math.imul(value ^ char.charCodeAt(0), 16777619) >>> 0
  return value
}

/** Every word adds to a few fixed places, so papers that share words get similar vectors. */
function standInVector(text: string): number[] {
  const vector = new Array<number>(SIZE).fill(0)
  for (const word of new Set(text.toLowerCase().match(/[a-z]{4,}/g))) {
    for (const salt of ['a', 'b', 'c']) {
      const h = hash(salt + word)
      vector[h % SIZE]! += h & 0x10000 ? 1 : -1
    }
  }
  const length = Math.hypot(...vector) || 1
  return vector.map((v) => v / length)
}

const toBase64 = (vector: number[]) => Buffer.from(Int8Array.from(vector, (v) => Math.round(v * 127)).buffer).toString('base64')

const lists = process.argv.slice(2).map((file) => JSON.parse(readFileSync(file, 'utf8')) as Entry[])
if (!lists.length) throw new Error('Give at least one saved reply')
// Taking turns between the lists gives both popular and new papers.
const found = new Map<string, Entry>()
for (let i = 0; found.size < COUNT && lists.some((l) => i < l.length); i++) {
  for (const list of lists) {
    const entry = list[i]
    if (entry?.paper.id && found.size < COUNT) found.set(entry.paper.id, entry)
  }
}

const papers = [...found.values()].flatMap((entry) => {
  const paper = toPaperIn(entry.paper, entry.numComments)
  if (!paper) return []
  const vector = standInVector(`${paper.title} ${paper.abstract}`)
  return [{ ...paper, topics: topicsFor(paper.title, paper.abstract), embedding: toBase64(vector) }]
})

const note =
  'Real papers from the Hugging Face daily papers API, fetched once on 2026-12-24. The embeddings are stand-ins made from hashed words, not from the real model.'
writeFileSync(new URL('../seed/papers.json', import.meta.url), `${JSON.stringify({ note, stand_in_embeddings: true, papers }, null, 1)}\n`)
console.log(`Wrote ${papers.length} papers`)
