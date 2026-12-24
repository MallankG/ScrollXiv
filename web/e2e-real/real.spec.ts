import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import type { CandidateFile, Page as List, Paper } from '../src/types.ts'

const current = (page: Page) => page.locator('article.active')
const candidates = async (request: APIRequestContext) => {
  const reply = await request.get('/api/feed/candidates')
  expect(reply.ok()).toBe(true)
  return (await reply.json()) as CandidateFile
}

let problems: string[]
test.beforeEach(({ page }) => {
  problems = []
  page.on('pageerror', (error) => problems.push(error.message))
  // Catches a content policy that blocks something the app needs.
  page.on('console', (m) => void (m.type() === 'error' && /policy/i.test(m.text()) && problems.push(m.text())))
})
test.afterEach(() => expect(problems).toEqual([]))

test('the candidate file has papers with usable embeddings', async ({ request }) => {
  const { dim, items } = await candidates(request)
  expect(dim).toBe(384)
  expect(items.length).toBeGreaterThan(0)
  for (const { id, embedding, quality } of items) {
    if (embedding !== null) expect(Buffer.from(embedding, 'base64').length, id).toBe(384)
    expect(quality, id).toBeGreaterThanOrEqual(0)
    expect(quality, id).toBeLessThanOrEqual(1)
  }
})

test('For You loads and swipes without repeats', async ({ page, request }) => {
  const { items } = await candidates(request)
  await page.goto('/')
  await page.getByRole('button', { name: 'Skip' }).click()
  const seen = new Set<string>()
  const steps = Math.min(4, items.length)
  for (let i = 0; i < steps; i++) {
    await expect(current(page)).toHaveAttribute('aria-posinset', String(i + 1))
    seen.add((await current(page).getAttribute('data-paper'))!)
    await page.keyboard.press('ArrowDown')
  }
  expect(seen.size).toBe(steps)
})

test('New Today loads every tab', async ({ page }) => {
  await page.goto('/new')
  for (const name of ['Today', 'This week', 'Rising', 'Videos']) {
    await page.getByRole('tab', { name }).click()
    await expect(current(page).or(page.getByRole('heading', { name: 'Nothing here yet' })).first()).toBeVisible()
  }
})

test('search finds a known paper and opens it as a feed', async ({ page, request }) => {
  const paper = (await candidates(request)).items[0]!
  const words = paper.title.split(/\s+/).filter((w) => /^[A-Za-z]{4,}$/.test(w)).slice(0, 4).join(' ') || paper.id
  await page.goto('/search')
  await page.getByRole('combobox', { name: 'Search papers' }).fill(words)
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await page.locator(`a.row[href*="${encodeURIComponent(paper.id)}"]`).click()
  await expect(current(page)).toHaveAttribute('data-paper', paper.id)
})

test('saving works and is counted by the server', async ({ page, request }) => {
  const paper = (await candidates(request)).items[0]!
  await page.goto(`/abs/${paper.id}`)
  const close = page.getByRole('button', { name: 'Close' })
  await expect(current(page)).toBeVisible()
  if (await close.isVisible()) await close.click()
  const saved = page.waitForResponse((r) => r.url().endsWith('/react') && r.request().method() === 'POST')
  await current(page).getByRole('button', { name: /^Save/ }).click()
  const reply = await saved
  expect(reply.status()).toBe(200)
  expect((await reply.json()).saves).toBeGreaterThanOrEqual(1)
  await page.goto('/saved')
  await expect(page.locator('a.row')).toHaveCount(1)
  // Leaves the numbers as they were.
  await page.locator('a.row').click()
  const removed = page.waitForResponse((r) => r.url().endsWith('/react'))
  await current(page).getByRole('button', { name: /^Save/ }).click()
  expect((await removed).status()).toBe(200)
})

test('a paper link has a preview for sharing and opens with details', async ({ page, request }) => {
  const paper = (await candidates(request)).items[0]!
  const html = await (await request.get(`/abs/${paper.id}`)).text()
  expect(html).toMatch(/<meta property="og:title"/)
  expect(html).not.toContain('<title>ScrollXiv: research papers in short videos</title>')
  await page.goto(`/abs/${paper.id}`)
  await expect(page.getByRole('heading', { name: 'Abstract' })).toBeVisible()
})

test('usage events are accepted', async ({ page }) => {
  await page.goto('/new')
  await expect(current(page).or(page.getByRole('heading', { name: 'Nothing here yet' })).first()).toBeVisible()
  test.skip(!(await current(page).isVisible()), 'no papers today')
  const sent = page.waitForResponse('**/api/events')
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
    document.dispatchEvent(new Event('visibilitychange'))
  })
  expect((await sent).ok()).toBe(true)
})

test('a published video plays and seeks', async ({ page, request }) => {
  const { items } = (await (await request.get('/api/feed/videos')).json()) as List<Paper>
  test.skip(!items.length, 'no video is published yet')
  const { url } = items[0]!.video!
  const part = await request.get(url, { headers: { Range: 'bytes=0-99' } })
  expect(part.status()).toBe(206)
  expect((await part.body()).length).toBe(100)

  await page.goto('/new')
  await page.getByRole('tab', { name: 'Videos' }).click()
  const video = current(page).locator('video')
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime), { timeout: 15_000 }).toBeGreaterThan(0.3)
  const middle = Math.floor(items[0]!.video!.duration / 2)
  await current(page).getByRole('slider', { name: 'Seek' }).fill(String(middle))
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime)).toBeGreaterThanOrEqual(middle)
})

test('the words never cover the picture, on any screen', async ({ page, request }) => {
  const { items } = (await (await request.get('/api/feed/videos')).json()) as List<Paper>
  test.skip(!items.length, 'no video is published yet')
  await page.goto('/new')
  await page.getByRole('tab', { name: 'Videos' }).click()
  const caption = current(page).locator('.caption')
  for (const [width, height] of [[360, 640], [375, 667], [390, 844], [430, 932], [820, 1180], [1100, 700], [1440, 900]] as const) {
    await page.setViewportSize({ width, height })
    await expect(caption).toBeVisible({ timeout: 15_000 })
    const gap = await current(page).evaluate((reel) => {
      reel.querySelector('.caption span')!.textContent = 'Then softmax turns the scores into' // as long as a line can be
      const video = reel.querySelector('video')!
      const box = video.getBoundingClientRect()
      const shown = Math.min(box.height, (box.width * video.videoHeight) / video.videoWidth)
      return reel.querySelector('.caption')!.getBoundingClientRect().top - (box.top + shown * 0.761) // videos leave the rest empty
    })
    expect(gap, `${width} by ${height}`).toBeGreaterThanOrEqual(0)
  }
})
