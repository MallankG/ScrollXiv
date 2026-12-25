import { z } from 'zod'
import { ApiError, toIso } from './http.ts'
import { paperId } from './ids.ts'
import { HOT, STARS_GAINED } from './score.ts'
import { TOPIC_IDS, topicsFor } from './topics.ts'

/** Unrelated papers score about 0.75, so anything below this is not worth showing or storing. */
const SIMILAR_ENOUGH = 0.8

const count = z.number().int().min(0).max(1e9).nullish()

export const idField = z.string().max(100).transform((text, ctx) => {
  const id = paperId(text)
  if (!id) ctx.addIssue({ code: 'custom', message: 'not an arXiv id' })
  return id ?? z.NEVER
})

export const dateField = z.string().max(40).transform((text, ctx) => {
  const date = new Date(text)
  if (!/^\d{4}-\d{2}-\d{2}/.test(text) || Number.isNaN(date.getTime())) {
    ctx.addIssue({ code: 'custom', message: 'not an ISO date' })
    return z.NEVER
  }
  return toIso(date)
})

export const paperIn = z.object({
  id: idField,
  version: z.number().int().min(1).max(1000).nullish(),
  title: z.string().trim().min(1).max(1000),
  authors: z.array(z.string().max(300)).max(10_000).transform((names) => names.slice(0, 100)),
  abstract: z.string().max(20_000),
  summary: z.string().max(4000).nullish(),
  topics: z.array(z.enum(TOPIC_IDS)).max(TOPIC_IDS.length).nullish(),
  license: z.string().max(300).nullish(),
  code_url: z.url({ protocol: /^https?$/ }).max(500).nullish(),
  published_at: dateField,
  featured_at: dateField.nullish(),
  embedding: z.string().regex(/^[A-Za-z0-9+/]{512}$/, 'must be base64 of 384 bytes').nullish(),
  votes: count,
  comments: count,
  stars: count,
  similar: z.array(z.tuple([idField, z.number().min(-1.01).max(1.01)])).max(50).nullish(),
})
export type PaperIn = z.output<typeof paperIn>

export type Video = {
  id: string
  url: string
  thumbnail: string
  captions: string
  title: string
  takeaway: string
  duration: number
  width: number
  height: number
  published_at: string
}

export type Paper = {
  id: string
  title: string
  authors: string[]
  summary: string
  topics: string[]
  code_url: string | null
  published_at: string
  featured_at: string | null
  votes: number
  comments: number
  stars: number
  stars_gained: number
  likes: number
  saves: number
  requests: number
  hot: number
  reason: string | null
  video: Video | null
}

type VideoRow = Omit<Video, 'url' | 'thumbnail' | 'captions'> & { video_key: string; thumbnail_key: string; captions_key: string }
export type PaperRow = Omit<Paper, 'authors' | 'topics' | 'reason' | 'video'> & { authors: string; topics: string; video: string | null }

const VIDEO_FIELDS = ['id', 'video_key', 'thumbnail_key', 'captions_key', 'title', 'takeaway', 'duration', 'width', 'height', 'published_at']

/** Use with `FROM papers p LEFT JOIN videos v ON v.id = p.video_id`. */
export const PAPER_COLUMNS = `p.id, p.title, p.authors, p.summary, p.topics, p.code_url, p.published_at, p.featured_at, p.votes, p.comments,
  p.stars, p.stars_gained, p.likes, p.saves, p.requests, p.hot,
  CASE WHEN v.id IS NULL THEN NULL ELSE json_object(${VIDEO_FIELDS.map((f) => `'${f}', v.${f}`).join(', ')}) END AS video`

export function toVideo(row: VideoRow): Video {
  const { video_key, thumbnail_key, captions_key, ...rest } = row
  return { ...rest, url: `/media/${video_key}`, thumbnail: `/media/${thumbnail_key}`, captions: `/media/${captions_key}` }
}

/** Lists carry the first ten authors, which keeps papers with hundreds of authors small. */
export function toPaper(row: PaperRow, maxAuthors = 10): Paper {
  return {
    id: row.id,
    title: row.title,
    authors: (JSON.parse(row.authors) as string[]).slice(0, maxAuthors),
    summary: row.summary,
    topics: JSON.parse(row.topics),
    code_url: row.code_url,
    published_at: row.published_at,
    featured_at: row.featured_at,
    votes: row.votes,
    comments: row.comments,
    stars: row.stars,
    stars_gained: row.stars_gained,
    likes: row.likes,
    saves: row.saves,
    requests: row.requests,
    hot: row.hot,
    reason: reasonFor(row),
    video: row.video ? toVideo(JSON.parse(row.video)) : null,
  }
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n.toLocaleString('en-US')} ${n === 1 ? one : many}`
}

/** Why a paper is shown, such as "120 votes, 900 new stars this week". */
export function reasonFor(p: Pick<Paper, 'votes' | 'stars' | 'stars_gained' | 'comments' | 'likes' | 'saves' | 'requests'>): string | null {
  const parts: string[] = []
  if (p.votes) parts.push(plural(p.votes, 'vote'))
  if (p.stars_gained) parts.push(`${plural(p.stars_gained, 'new star')} this week`)
  else if (p.stars) parts.push(plural(p.stars, 'GitHub star'))
  const viewers = p.likes + p.saves
  if (viewers) parts.push(plural(viewers, 'like or save', 'likes and saves'))
  if (p.requests) parts.push(plural(p.requests, 'video request'))
  if (!parts.length && p.comments) parts.push(plural(p.comments, 'comment'))
  return parts.slice(0, 2).join(', ') || null
}

/** Loads papers in the order of the ids and leaves out unknown ones. */
export async function loadPapers(db: D1Database, ids: string[]): Promise<Paper[]> {
  if (!ids.length) return []
  const { results } = await db
    .prepare(
      `SELECT ${PAPER_COLUMNS} FROM json_each(?) j JOIN papers p ON p.id = j.value
       LEFT JOIN videos v ON v.id = p.video_id ORDER BY j.key`,
    )
    .bind(JSON.stringify(ids))
    .all<PaperRow>()
  return results.map((row) => toPaper(row))
}

/** Reads one field of a paper inside json_each. */
const field = (name: string) => `json_extract(j.value, '$.${name}')`

/**
 * Adds papers and, unless `onlyNew`, updates the ones we have. A field that is null or missing never erases
 * what is stored, and a paper that did not change is not written.
 */
export async function savePapers(db: D1Database, papers: PaperIn[], { onlyNew = false } = {}): Promise<void> {
  const unique = [...new Map(papers.map((p) => [p.id, p])).values()]
  if (!unique.length) return
  const rows = JSON.stringify(
    unique.map(({ similar, ...p }) => ({ ...p, guess: topicsFor(p.title, p.abstract) })),
  )
  const ids = JSON.stringify(unique.map((p) => p.id))
  const plain = ['version', 'title', 'abstract', 'summary', 'license', 'code_url', 'published_at', 'featured_at', 'embedding', 'votes', 'comments', 'stars']
  // json_extract gives arrays back as JSON text, which is how they are stored.
  const updated = [...plain, 'authors', 'topics']
  const next = updated.map((name) => `coalesce(${field(name)}, papers.${name})`)

  const statements = [
    db
      .prepare(
        `INSERT INTO papers (id, version, title, authors, abstract, summary, topics, license, code_url, published_at, featured_at, added_at,
           embedding, votes, comments, stars)
         SELECT ${field('id')}, ${field('version')}, ${field('title')}, ${field('authors')}, ${field('abstract')},
           coalesce(${field('summary')}, ''), coalesce(${field('topics')}, ${field('guess')}), ${field('license')}, ${field('code_url')},
           ${field('published_at')}, ${field('featured_at')}, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), ${field('embedding')},
           coalesce(${field('votes')}, 0), coalesce(${field('comments')}, 0), coalesce(${field('stars')}, 0)
         FROM json_each(?) j WHERE true ON CONFLICT(id) DO NOTHING`,
      )
      .bind(rows),
  ]
  if (!onlyNew) {
    statements.push(
      db
        .prepare(
          `UPDATE papers SET ${updated.map((name, i) => `${name} = ${next[i]}`).join(', ')}
           FROM json_each(?) j WHERE papers.id = ${field('id')}
             AND (${updated.map((name) => `papers.${name}`).join(', ')}) IS NOT (${next.join(', ')})`,
        )
        .bind(rows),
      db
        .prepare(
          `INSERT INTO paper_stats (paper_id, date, votes, comments, stars)
           SELECT id, date('now'), votes, comments, stars FROM papers WHERE id IN (SELECT value FROM json_each(?))
           ON CONFLICT(paper_id, date) DO UPDATE SET votes = excluded.votes, comments = excluded.comments, stars = excluded.stars
           WHERE (votes, comments, stars) IS NOT (excluded.votes, excluded.comments, excluded.stars)`,
        )
        .bind(ids),
    )
    const compared = unique.filter((p) => p.similar)
    if (compared.length) {
      // Three decimals are enough to rank, and keep tiny differences between runs from causing writes.
      const pairs = JSON.stringify(
        compared.flatMap((p) =>
          p.similar!.filter(([id, score]) => id !== p.id && score >= SIMILAR_ENOUGH).map(([id, score]) => [p.id, id, Math.round(score * 1000) / 1000]),
        ),
      )
      statements.push(
        db
          .prepare(
            `DELETE FROM similar WHERE paper_id IN (SELECT value FROM json_each(?))
             AND (paper_id, similar_id) NOT IN (SELECT value->>0, value->>1 FROM json_each(?))`,
          )
          .bind(JSON.stringify(compared.map((p) => p.id)), pairs),
        db
          .prepare(
            `INSERT INTO similar (paper_id, similar_id, score) SELECT value->>0, value->>1, value->>2 FROM json_each(?) WHERE true
             ON CONFLICT(paper_id, similar_id) DO UPDATE SET score = excluded.score WHERE score <> excluded.score`,
          )
          .bind(pairs),
      )
    }
    statements.push(
      db
        .prepare(`UPDATE papers SET stars_gained = ${STARS_GAINED} WHERE id IN (SELECT value FROM json_each(?)) AND stars_gained <> ${STARS_GAINED}`)
        .bind(ids),
    )
  }
  statements.push(
    db.prepare(`UPDATE papers SET hot = ${HOT} WHERE id IN (SELECT value FROM json_each(?)) AND abs(hot - ${HOT}) > 0.02 * hot`).bind(ids),
  )
  await db.batch(statements)
}

export function validId(text: string): string {
  const id = paperId(text)
  if (!id) throw new ApiError(400, 'bad_id', 'That is not an arXiv id')
  return id
}
