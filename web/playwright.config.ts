import { defineConfig, devices } from '@playwright/test'
import { launchOptions } from './e2e/browser.ts'

const PORT = 4317

export default defineConfig({
  testDir: 'e2e',
  outputDir: 'test-results/e2e',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: 'list',
  use: { baseURL: `http://localhost:${PORT}`, trace: 'off', launchOptions, serviceWorkers: 'block' },
  webServer: { command: 'node e2e/mock-server.ts', port: PORT, env: { PORT: String(PORT) }, reuseExistingServer: false },
  projects: [
    { name: 'phone', use: { ...devices['Pixel 7'], viewport: { width: 390, height: 844 } } },
    { name: 'desktop', testIgnore: ['phone.spec.ts', 'sizes.spec.ts'], use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } },
  ],
})
