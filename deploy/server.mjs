/**
 * Runs the built Worker with Miniflare, Cloudflare's local copy of Workers, D1 and R2.
 * `wrangler dev` does the same but needs about 700 MB. This fits in the 512 MB of Render's free plan.
 *   node deploy/server.mjs --build   bundles the Worker and saves its settings (needs wrangler)
 *   node deploy/server.mjs           starts it on $PORT
 */
import { execFileSync } from 'node:child_process'
import { readFileSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'

const at = (path) => fileURLToPath(new URL(path, import.meta.url))
const fromWorker = createRequire(at('../worker/package.json'))
const settings = at('build/settings.json')

if (process.argv.includes('--build')) {
  const { unstable_getMiniflareWorkerOptions: read } = fromWorker('wrangler')
  execFileSync('node_modules/.bin/wrangler', ['deploy', '--dry-run', '--outdir', at('build')], { cwd: at('../worker'), stdio: 'inherit' })
  const { workerOptions } = read(at('../worker/wrangler.jsonc'))
  const { AUTO_PUBLISH, MAX_STORAGE_BYTES, HF_BASE } = workerOptions.bindings // never write a secret into the build
  writeFileSync(settings, JSON.stringify({ ...workerOptions, bindings: { AUTO_PUBLISH, MAX_STORAGE_BYTES, HF_BASE } }))
} else {
  // The copy that belongs to wrangler, so it matches the settings wrangler wrote.
  const { Miniflare, convertV4MiniflareOptions: convert } = createRequire(fromWorker.resolve('wrangler'))('miniflare')
  const { PORT = '10000', ADMIN_TOKEN, WORKER_TOKEN, DEVICE_SALT, PUBLIC_URL = '' } = process.env
  if (!ADMIN_TOKEN || !WORKER_TOKEN || !DEVICE_SALT) throw new Error('Set ADMIN_TOKEN, WORKER_TOKEN and DEVICE_SALT first.')
  const options = JSON.parse(readFileSync(settings, 'utf8'))
  const server = new Miniflare(convert({
    ...options,
    rootPath: at('build'),
    name: 'scrollxiv',
    modules: [{ type: 'ESModule', path: at('build/index.js') }],
    modulesRules: undefined,
    assets: { ...options.assets, directory: at('../web/dist') },
    bindings: { ...options.bindings, ADMIN_TOKEN, WORKER_TOKEN, DEVICE_SALT, PUBLIC_URL },
    host: '0.0.0.0',
    port: Number(PORT),
    cf: false,
    resourcePersistencePath: at('state/v3'),
  }))
  await server.ready
  console.log(`Listening on port ${PORT}`)
  for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => void server.dispose().then(() => process.exit(0)))
}
