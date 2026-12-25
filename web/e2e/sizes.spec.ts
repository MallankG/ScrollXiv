import { expect, test } from '@playwright/test'

const LONG = 'A Very Long Title About Retrieval Augmented Multi-Hop Reasoning With Hierarchical Memory, Tool Use and Self-Verification for Low-Resource Scientific Question Answering'

for (const [name, width, height] of [['a small phone', 360, 640], ['an older phone', 375, 667], ['a phone on its side', 844, 390], ['a tablet', 820, 1180], ['a laptop', 1280, 720]] as const) {
  test(`long texts leave every button visible on ${name}`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await page.route('**/api/feed/new*', async (route) => {
      const list = await (await route.fetch()).json()
      Object.assign(list.items[1], { title: LONG, video: null, summary: 'A long summary with many words. '.repeat(20), reason: '1200 votes, 90 comments, 12000 new stars this week' })
      await route.fulfill({ json: list })
    })
    await page.goto('/new')
    const current = page.locator('article.active')
    const fits = async (what: string) => {
      const cut = await current.evaluate((item) => {
        const feed = item.closest('.feed')!.getBoundingClientRect()
        const inside = (r: DOMRect) => r.top >= feed.top - 1 && r.bottom <= feed.bottom + 1 && r.left >= feed.left - 1 && r.right <= feed.right + 1
        // Something else lying on top of a control would take its taps.
        const covered = (e: Element, r: DOMRect) => { const top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return !e.contains(top) && !top?.contains(e) }
        return [...item.querySelectorAll('button, a, input')].filter((e) => { const r = e.getBoundingClientRect(); return !inside(r) || covered(e, r) }).map((e) => e.getAttribute('aria-label') ?? e.textContent)
      })
      expect(cut, what).toEqual([])
    }
    await expect(current.locator('.caption')).toBeVisible()
    await fits('video')
    if (width > height && width < 1100) {
      const [picture, words] = [(await current.locator('video').boundingBox())!, (await current.locator('.caption').boundingBox())!]
      expect(words.x).toBeGreaterThanOrEqual(picture.x + picture.width)
    }
    await page.keyboard.press('ArrowDown')
    await expect(current.getByRole('heading', { name: LONG })).toBeVisible()
    await page.waitForTimeout(600) // the scroll settles
    await fits('card')
  })
}
