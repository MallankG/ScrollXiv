import type { D1Migration } from 'cloudflare:test'
import type { Env } from '../src/env.ts'

declare global {
  namespace Cloudflare {
    interface Env extends AppEnv {
      MIGRATIONS: D1Migration[]
    }
    interface GlobalProps {
      mainModule: typeof import('../src/index.ts')
    }
  }
}
interface AppEnv extends Env {}
