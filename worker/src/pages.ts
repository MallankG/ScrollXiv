import type { Context } from 'hono'
import type { App, Env } from './env.ts'
import { paperId } from './ids.ts'

const PAGE_POLICY = [
  `default-src 'self'`,
  `script-src 'self'`,
  `style-src 'self' 'unsafe-inline'`, // animations set inline styles
  `img-src 'self' data: blob:`,
  `media-src 'self' blob:`,
  `font-src 'self'`,
  `connect-src 'self'`,
  `worker-src 'self'`,
  `manifest-src 'self'`,
  `object-src 'none'`,
  `base-uri 'none'`,
  `form-action 'self'`,
  `frame-ancestors 'none'`,
].join('; ')

export const DATA_POLICY = `default-src 'none'; frame-ancestors 'none'; sandbox`

export const SECURITY_HEADERS = {
  'X-Content-Type-Options': 'nosniff',
  'X-Frame-Options': 'DENY',
  'Referrer-Policy': 'strict-origin-when-cross-origin',
  'Permissions-Policy': 'camera=(), microphone=(), geolocation=(), payment=()',
  'Cross-Origin-Opener-Policy': 'same-origin',
  'Strict-Transport-Security': 'max-age=31536000',
}

const withPolicy = (response: Response) => {
  const page = new Response(response.body, response)
  page.headers.set('Content-Security-Policy', PAGE_POLICY)
  return page
}

export async function appFiles(c: Context<App>) {
  const url = new URL(c.req.url)
  // Cloudflare redirects /index.html to /, and an offline copy of a redirect cannot open a page.
  if (url.pathname === '/index.html') url.pathname = '/'
  return withPolicy(await c.env.ASSETS.fetch(new Request(url, c.req.raw)))
}

const escapeHtml = (text: string) =>
  text.replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char] ?? char)

type Preview = { id: string; title: string; summary: string; abstract: string; thumbnail_key: string | null; width: number | null; height: number | null }

const findPreview = (env: Env, id: string) =>
  env.DB.prepare(
    `SELECT p.id, p.title, p.summary, substr(p.abstract, 1, 400) AS abstract, v.thumbnail_key, v.width, v.height
     FROM papers p LEFT JOIN videos v ON v.id = p.video_id WHERE p.id = ?`,
  )
    .bind(id)
    .first<Preview>()

/** The app page with a title and preview for the paper, so shared links look right in chats. */
export async function sharePage(c: Context<App>) {
  const own = new URL(c.req.url).origin
  const origin = c.env.PUBLIC_URL || own // another site may show our pages under its own address
  const page = withPolicy(await c.env.ASSETS.fetch(new Request(`${own}/`)))
  const id = paperId(c.req.param('id') ?? '')
  const paper = page.ok && id ? await findPreview(c.env, id).catch(() => null) : null
  if (!paper) return page

  page.headers.delete('ETag') // it describes the page before our changes
  page.headers.set('Cache-Control', 'public, max-age=300')
  const title = `${paper.title} | ScrollXiv`
  const text = paper.summary || paper.abstract
  const description = text.length > 200 ? `${text.slice(0, 199).trimEnd()}…` : text
  const link = `${origin}/abs/${paper.id}`
  const tags: [string, string, string][] = [
    ['name', 'description', description],
    ['property', 'og:site_name', 'ScrollXiv'],
    ['property', 'og:type', 'article'],
    ['property', 'og:title', paper.title],
    ['property', 'og:description', description],
    ['property', 'og:url', link],
    ['name', 'twitter:card', paper.thumbnail_key ? 'summary_large_image' : 'summary'],
    ['name', 'twitter:title', paper.title],
    ['name', 'twitter:description', description],
  ]
  if (paper.thumbnail_key) {
    const image = `${origin}/media/${paper.thumbnail_key}`
    tags.push(
      ['property', 'og:image', image],
      ['property', 'og:image:width', String(paper.width)],
      ['property', 'og:image:height', String(paper.height)],
      ['name', 'twitter:image', image],
    )
  }
  const html =
    tags.map(([kind, name, value]) => `<meta ${kind}="${name}" content="${escapeHtml(value)}">`).join('') +
    `<link rel="canonical" href="${escapeHtml(link)}">`
  const remove = { element: (element: Element) => void element.remove() }
  return new HTMLRewriter()
    .on('title', { element: (element) => void element.setInnerContent(title) }) // escapes the text itself
    .on('meta[property^="og:"]', remove)
    .on('meta[name^="twitter:"]', remove)
    .on('meta[name="description"]', remove)
    .on('link[rel="canonical"]', remove)
    .on('head', { element: (element) => void element.append(html, { html: true }) })
    .transform(page)
}
