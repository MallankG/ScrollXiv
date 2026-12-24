import { expect, test } from '@playwright/test'

// Wide screens always show the details, so this only exists on phones.
test('swiping left on a card opens its details', async ({ page }) => {
  await page.goto('/new')
  await page.getByRole('tab', { name: 'Rising' }).click()
  await expect(page.locator('article.active')).toHaveAttribute('data-paper', '2612.10056')
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: 300, y: 300 }] })
  for (let x = 280; x >= 100; x -= 20) await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x, y: 300 }] })
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
  await expect(page.getByRole('dialog', { name: 'Details' })).toBeVisible()
})
