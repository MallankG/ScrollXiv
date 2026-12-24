import { expect, test, type Page } from '@playwright/test'

// These need the real service worker. The test server answers it like the real one would.
test.use({ serviceWorkers: 'allow' })

const controlled = (page: Page) => page.waitForFunction(() => navigator.serviceWorker.controller !== null)
const stored = (page: Page) =>
  page.evaluate(async () => {
    const out: Record<string, string[]> = {}
    for (const name of await caches.keys()) out[name] = (await (await caches.open(name)).keys()).map((r) => new URL(r.url).pathname)
    return out
  })

test('saved papers and the last feed open without a connection', async ({ page, context }) => {
  await page.goto('/new')
  await controlled(page)
  await page.reload() // now everything passes through the service worker
  await page.locator('article.active').getByRole('button', { name: /^Save/ }).click()
  await expect.poll(async () => (await stored(page))['api-1'] ?? []).toContain('/api/feed/new')

  await context.setOffline(true)
  await page.goto('/saved')
  await expect(page.getByText('You are offline. Saved papers still work.')).toBeVisible()
  await page.getByRole('link', { name: /Most Attention Heads/ }).click()
  await expect(page.locator('article.active')).toContainText('Most attention heads can rest')
  await page.goto('/new')
  await expect(page.locator('article.active')).toBeVisible()
  await page.goto('/search?q=never-asked')
  await expect(page.getByRole('heading', { name: 'You are offline' })).toBeVisible()
})

test('a watched video plays and seeks without a connection', async ({ page, context }) => {
  test.slow()
  await page.goto('/new')
  await controlled(page)
  await page.reload()
  const video = page.locator('article.active video')
  // Watching half of the 12 seconds is what makes it worth keeping.
  await expect.poll(async () => (await stored(page))['videos-1'] ?? [], { timeout: 20_000 }).toEqual(['/media/clip0.mp4'])
  await context.setOffline(true)
  await page.reload()
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime)).toBeGreaterThan(0.2)
  await page.locator('article.active').getByRole('slider', { name: 'Seek' }).fill('9')
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime)).toBeGreaterThan(9.1)
})

test('the review desk leaves nothing in any cache', async ({ page }) => {
  await page.goto('/admin')
  await controlled(page)
  await page.reload()
  await page.getByLabel('Admin token').fill('test-token')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.getByRole('button', { name: 'Queue' }).click()
  await expect(page.getByText('The layout check failed for scene 4')).toBeVisible()
  const paths = Object.values(await stored(page)).flat()
  expect(paths.filter((p) => p.startsWith('/api/admin'))).toEqual([])
  expect(paths).toContain('/')
})
