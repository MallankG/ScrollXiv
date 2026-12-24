import { cloudflareTest, readD1Migrations } from '@cloudflare/vitest-pool-workers'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [
    cloudflareTest(async () => ({
      wrangler: { configPath: './wrangler.jsonc' },
      miniflare: {
        // A small stand-in for ../web/dist, so these tests do not need the app to be built.
        assets: {
          directory: './test/site',
          binding: 'ASSETS',
          routerConfig: { has_user_worker: true },
          assetConfig: { not_found_handling: 'single-page-application' },
        },
        bindings: {
          MIGRATIONS: await readD1Migrations('./migrations'),
          ADMIN_TOKEN: 'test-admin-token',
          WORKER_TOKEN: 'test-worker-token',
          DEVICE_SALT: 'test-salt',
        },
      },
    })),
  ],
  test: { setupFiles: ['./test/setup.ts'], restoreMocks: true, testTimeout: 30_000 },
})
