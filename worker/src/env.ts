export interface Env {
  DB: D1Database
  MEDIA: R2Bucket
  ASSETS: Fetcher
  RATE_DEVICE: RateLimit
  RATE_IP: RateLimit
  RATE_STRICT: RateLimit
  ADMIN_TOKEN: string
  WORKER_TOKEN: string
  DEVICE_SALT: string
  AUTO_PUBLISH: string
  MAX_STORAGE_BYTES: string
  HF_BASE: string
}

export type App = { Bindings: Env }
