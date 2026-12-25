import { expect, test, type Page } from '@playwright/test'

const current = (page: Page) => page.locator('article.active')
const isPhone = () => test.info().project.name === 'phone'

/** Moves to the next item the way people do: a finger on phones, the wheel on computers. */
async function swipe(page: Page) {
  const before = await current(page).getAttribute('data-paper')
  if (isPhone()) {
    const cdp = await page.context().newCDPSession(page)
    // Clearly more than half an item, so it does not depend on being fast enough to count as a flick.
    const point = (y: number) => [{ x: 150, y }]
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: point(690) })
    for (let y = 650; y >= 130; y -= 40) await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: point(y) })
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
  } else {
    await page.mouse.move(600, 450)
    await page.mouse.wheel(0, 500)
  }
  await expect(current(page)).not.toHaveAttribute('data-paper', before!)
}

/** The item fills the feed exactly, so snapping worked. */
const isAligned = (page: Page) =>
  expect.poll(() => page.evaluate(() => {
    const feed = document.querySelector('.feed')!.getBoundingClientRect()
    const item = document.querySelector('article.active')!.getBoundingClientRect()
    return Math.abs(feed.top - item.top) + Math.abs(feed.bottom - item.bottom)
  })).toBeLessThan(2)

async function start(page: Page) {
  await page.goto('/')
  for (const name of ['Robotics', 'Language models', 'Speech and audio']) await page.getByRole('button', { name }).click()
  await page.getByRole('button', { name: 'Start scrolling' }).click()
  await expect(current(page)).toBeVisible()
}

const openDetails = async (page: Page, button: string) => {
  await current(page).getByRole('button', { name: button }).click()
  return isPhone() ? page.getByRole('dialog') : page.getByRole('complementary', { name: 'Paper details' })
}

let problems: string[]
test.beforeEach(({ page }) => {
  problems = []
  page.on('pageerror', (error) => problems.push(error.message))
  page.on('console', (message) => {
    if (message.type() === 'error' && !message.text().startsWith('Failed to load resource')) problems.push(message.text())
  })
})
test.afterEach(() => expect(problems).toEqual([]))

test('first visit: pick topics and swipe through a feed without repeats', async ({ page }) => {
  await start(page)
  const seen = new Set<string>()
  for (let i = 0; i < 6; i++) {
    seen.add((await current(page).getAttribute('data-paper'))!)
    expect(await page.locator('video').count()).toBeLessThanOrEqual(3)
    await isAligned(page)
    await swipe(page)
  }
  expect(seen.size).toBe(6)

  await page.reload()
  await expect(current(page)).toBeVisible()
  expect(seen).not.toContain(await current(page).getAttribute('data-paper'))
})

test('a video plays muted with captions, and one tap turns on the sound', async ({ page }) => {
  await page.goto('/new')
  const video = current(page).locator('video')
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime)).toBeGreaterThan(0.3)
  expect(await video.evaluate((v: HTMLVideoElement) => v.muted)).toBe(true)
  await expect(current(page).locator('.caption')).toContainText('Every word looks at every other word.')
  await expect(current(page)).toContainText('AI-generated. May contain mistakes.')

  await video.click({ position: { x: 120, y: 200 } })
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.muted)).toBe(false)
  await page.waitForTimeout(400) // longer than a double tap
  await video.click({ position: { x: 120, y: 200 } })
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.paused)).toBe(true)

  await current(page).getByRole('slider', { name: 'Seek' }).fill('8')
  await expect(current(page).locator('.caption')).toContainText('This paper keeps only the ones that matter.')
})

test('double tap likes, holding plays at double speed', async ({ page }) => {
  await page.goto('/new')
  const video = current(page).locator('video')
  await video.dblclick({ position: { x: 120, y: 200 } })
  await expect(current(page).getByRole('button', { name: /^Like/ })).toHaveAttribute('aria-pressed', 'true')
  const box = (await video.boundingBox())!
  await page.mouse.move(box.x + 120, box.y + 200)
  await page.mouse.down()
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.playbackRate)).toBe(2)
  await expect(page.getByText('2x speed')).toBeVisible()
  await page.mouse.up()
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.playbackRate)).toBe(1)
})

test('captions sit above the controls and nothing overlaps the buttons', async ({ page }) => {
  await page.goto('/new')
  await expect(current(page).locator('.caption')).toBeVisible()
  const box = async (selector: string) => (await current(page).locator(selector).boundingBox())!
  const [caption, scrub, rail] = [await box('.caption span'), await box('.scrub'), await box('.rail')]
  expect(caption.y + caption.height).toBeLessThan(scrub.y)
  expect(caption.x + caption.width).toBeLessThanOrEqual(rail.x)
  if (isPhone()) expect(rail.y + rail.height).toBeLessThanOrEqual(scrub.y + 2)
  else expect(scrub.x + scrub.width).toBeLessThanOrEqual(rail.x)
})

test('sources follow the video, and a sentence can be opened', async ({ page }) => {
  await page.goto('/new')
  const details = await openDetails(page, 'Sources')
  await expect(details.locator('.now-playing')).toContainText('Attention cost grows as O(n2)')
  await details.getByText('All sentences and their sources').click()
  await details.getByRole('button', { name: /Most of those looks are wasted/ }).click()
  await expect(details.locator('.now-playing')).toContainText('We find that 71% of heads')
  await expect(details.getByRole('heading', { name: 'Similar papers' })).toBeVisible()
  await expect(details.locator('.abstract em')).toHaveText('active')
})

test('New Today has tabs that keep the server order', async ({ page }) => {
  await page.goto('/new')
  await expect(current(page)).toHaveAttribute('data-paper', '2612.10001')
  await page.getByRole('tab', { name: 'Rising' }).click()
  await expect(current(page)).toHaveAttribute('data-paper', '2612.10056')
  await page.getByRole('tab', { name: 'Rising' }).press('ArrowRight')
  await expect(page.getByRole('tab', { name: 'Videos' })).toBeFocused()
  await expect(current(page)).toHaveAttribute('aria-setsize', '3')
})

test('search: suggestions, filters, and results as a feed', async ({ page }) => {
  await page.goto('/search')
  const box = page.getByRole('combobox', { name: 'Search papers' })
  await box.fill('robots')
  await expect(page.getByRole('option').first()).toContainText('Robots That Learn')
  await box.press('Enter')
  await expect(page.getByText('4 papers for “robots”')).toBeVisible()
  await page.getByRole('link', { name: /Part 3/ }).click()
  await expect(current(page)).toHaveAttribute('data-paper', '2612.10030')
  await isAligned(page)
  await swipe(page)
  await expect(current(page)).toHaveAttribute('data-paper', '2612.10044')
  await page.getByRole('button', { name: 'Back' }).click()
  await page.getByRole('button', { name: 'Has video' }).click()
  await expect(page.getByText('1 paper for “robots”')).toBeVisible()
  await expect(page).toHaveURL(/has_video=1/)
})

test('a shared paper link opens with details', async ({ page }) => {
  await page.goto('/abs/2612.10004v2')
  const details = isPhone() ? page.getByRole('dialog', { name: 'Details' }) : page.getByRole('complementary', { name: 'Paper details' })
  await expect(details.getByRole('heading', { name: 'Gaussian Splatting From Four Photos' }).first()).toBeVisible()
  await expect(details.getByRole('link', { name: 'Read on arXiv' })).toHaveAttribute('href', 'https://arxiv.org/abs/2612.10004')
})

test('save, reload, and find it again', async ({ page }) => {
  await page.goto('/new')
  await current(page).getByRole('button', { name: /^Save/ }).click()
  await page.goto('/saved')
  await page.getByRole('link', { name: /Most Attention Heads/ }).click()
  await expect(current(page)).toHaveAttribute('data-paper', '2612.10001')
})

test('everything works from the keyboard', async ({ page }) => {
  await page.goto('/new')
  await expect(current(page)).toBeVisible()
  await page.keyboard.press('ArrowDown')
  await expect(current(page)).toHaveAttribute('data-paper', '2612.10002')
  await isAligned(page)
  await page.keyboard.press('l')
  await expect(current(page).getByRole('button', { name: /^Like/ })).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press(' ')
  await expect.poll(() => current(page).locator('video').evaluate((v: HTMLVideoElement) => v.paused)).toBe(true)
  await current(page).getByRole('button', { name: /Why am I seeing this/ }).focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog', { name: 'Why am I seeing this?' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(current(page).getByRole('button', { name: /Why am I seeing this/ })).toBeFocused()
  await page.keyboard.press('ArrowUp')
  await expect(current(page)).toHaveAttribute('data-paper', '2612.10001')
})

test('reduced motion: videos wait and drawings stand still', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/new')
  await expect(page.getByRole('button', { name: 'Play video' })).toBeVisible()
  expect(await current(page).locator('video').evaluate((v: HTMLVideoElement) => v.paused)).toBe(true)
})

test('usage events are sent together, and not at all after opting out', async ({ page }) => {
  const sent: { events: { kind: string }[] }[] = []
  await page.route('/api/events', async (route) => {
    sent.push(route.request().postDataJSON())
    await route.fulfill({ status: 202, json: {} })
  })
  const leave = () => page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
    document.dispatchEvent(new Event('visibilitychange'))
  })
  await page.goto('/new')
  await swipe(page)
  await leave()
  await expect.poll(() => sent.length).toBe(1)
  expect(sent[0]!.events.length).toBeGreaterThanOrEqual(2)

  await page.goto('/settings')
  await page.getByRole('switch', { name: /Share anonymous activity/ }).click()
  await page.goto('/new')
  await swipe(page)
  await leave()
  await page.waitForTimeout(300)
  expect(sent).toHaveLength(1)
})

for (const [status, title] of [[429, 'ScrollXiv is busy right now'], [503, 'ScrollXiv is busy right now'], [500, 'Something went wrong on our side']] as const) {
  test(`a friendly message for error ${status}, and trying again works`, async ({ page }) => {
    await page.route('/api/feed/new*', (route) => route.fulfill({ status, json: { error: { code: 'x', message: 'x' } } }))
    await page.goto('/new')
    await expect(page.getByRole('heading', { name: title })).toBeVisible()
    await page.unroute('/api/feed/new*')
    await page.getByRole('button', { name: 'Try again' }).click()
    await expect(current(page)).toBeVisible()
  })
}

test('review desk: sign in, compare with sources, approve', async ({ page }) => {
  await page.goto('/admin')
  await page.getByLabel('Admin token').fill('wrong')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toHaveText('That token is not right.')
  await page.getByLabel('Admin token').fill('test-token')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.getByRole('button', { name: /Most of those looks are wasted/ }).click()
  await expect.poll(() => page.locator('.review video').evaluate((v: HTMLVideoElement) => v.currentTime)).toBe(3)
  await page.getByRole('button', { name: 'Approve and publish' }).click()
  await expect(page.getByText('No videos are waiting for review.')).toBeVisible()
  await page.getByRole('button', { name: 'Queue' }).click()
  await expect(page.getByText('The layout check failed for scene 4')).toBeVisible()
})

test('no page scrolls sideways, and buttons are big enough to tap', async ({ page }) => {
  await page.goto('/new')
  await expect(current(page)).toBeVisible()
  for (const path of ['/new', '/search', '/search?q=robots', '/saved', '/settings', '/abs/2612.10001', '/admin']) {
    await page.goto(path)
    await page.waitForTimeout(400)
    const { wide, small } = await page.evaluate(() => ({
      wide: Math.max(document.documentElement.scrollWidth - innerWidth, ...[...document.querySelectorAll('.screen')].map((e) => e.scrollWidth - e.clientWidth)),
      small: [...document.querySelectorAll<HTMLElement>('button, select, .button, .nav-link, input:not([type=radio])')]
        .filter((e) => e.checkVisibility() && !e.closest('[inert], label, .feed-steps'))
        .filter((e) => { const r = e.getBoundingClientRect(); return r.height > 0 && r.height < 44 && !e.classList.contains('text-button') })
        .map((e) => `${e.tagName} ${e.textContent} ${Math.round(e.getBoundingClientRect().height)}`),
    }))
    expect(wide, path).toBeLessThanOrEqual(0)
    const [main, nav] = [(await page.locator('main').boundingBox())!, (await page.locator('.nav').boundingBox())!]
    expect(isPhone() ? nav.y - (main.y + main.height) : main.x - (nav.x + nav.width), `${path}: gap beside the menu`).toBeLessThanOrEqual(1)
    expect(small, path).toEqual([])
  }
})
