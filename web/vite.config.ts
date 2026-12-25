import { readFileSync } from 'node:fs'
import { build, type Plugin } from 'vite'
import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

/** Builds src/sw/sw.ts into dist/sw.js with the list of app files baked in. */
function serviceWorker(): Plugin {
  let files: string[] = []
  let outDir = 'dist'
  return {
    name: 'scrollxiv-service-worker',
    apply: 'build',
    configResolved(config) {
      outDir = config.build.outDir
    },
    writeBundle(_options, bundle) {
      files = Object.keys(bundle)
        .filter((name) => /\.(js|css|woff2)$/.test(name))
        .map((name) => `/${name}`)
    },
    async closeBundle() {
      if (!files.length) return
      const precache = ['/', '/manifest.webmanifest', '/icon.svg', ...files.sort()]
      // index.html has no hash in its name, so its contents decide the version.
      const html = readFileSync(`${outDir}/index.html`, 'utf8')
      let hash = 5381
      for (const char of html + precache.join()) hash = ((hash * 33) ^ char.charCodeAt(0)) >>> 0
      await build({
        configFile: false,
        publicDir: false,
        logLevel: 'warn',
        define: { __PRECACHE__: JSON.stringify(precache), __VERSION__: JSON.stringify(hash.toString(36)) },
        build: {
          outDir,
          emptyOutDir: false,
          lib: { entry: 'src/sw/sw.ts', formats: ['iife'], name: 'sw', fileName: () => 'sw.js' },
        },
      })
    },
  }
}

const api = process.env.API_URL ?? 'http://localhost:8787'

export default defineConfig({
  plugins: [react(), serviceWorker()],
  // Fonts and icons stay files, so a strict content policy without data: works.
  build: { assetsInlineLimit: 0, target: 'es2022' },
  server: { proxy: { '/api': api, '/media': api }, fs: { allow: ['..'] } },
  test: {
    environment: 'jsdom',
    environmentOptions: { jsdom: { url: 'http://localhost/' } },
    include: ['src/**/*.test.{ts,tsx}'],
    setupFiles: ['src/test/setup.ts'],
    restoreMocks: true,
  },
})
