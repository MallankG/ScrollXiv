import { defineConfig, devices } from '@playwright/test'
import { launchOptions } from '../e2e/browser.ts'

/** Runs against a real server. Start it first, then: BASE_URL=http://localhost:8787 npm run e2e:real */
export default defineConfig({
  testDir: '.',
  outputDir: '../test-results/e2e-real',
  reporter: 'list',
  workers: 1, // the real server limits how fast one address may ask
  use: { baseURL: process.env.BASE_URL ?? 'http://localhost:8787', trace: 'off', launchOptions, serviceWorkers: 'block' },
  projects: [
    { name: 'phone', use: { ...devices['Pixel 7'], viewport: { width: 390, height: 844 } } },
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } },
  ],
})
