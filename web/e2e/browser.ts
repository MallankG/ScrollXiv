import { existsSync } from 'node:fs'

/** Some machines come with a browser. Everywhere else, for example in CI, Playwright uses its own. */
const INSTALLED = '/opt/pw-browsers/chromium'
export const launchOptions = existsSync(INSTALLED) ? { executablePath: INSTALLED } : {}
