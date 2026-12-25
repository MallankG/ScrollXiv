#!/usr/bin/env bash
# Render's build step. Fills a database with the sample papers and demo videos, so the site starts ready.
# Render's free plan keeps no files, so every restart goes back to exactly this data.
set -euo pipefail
cd "$(dirname "$0")/.."
export WRANGLER_SEND_METRICS=false CI=1
: "${WORKER_TOKEN:?}" "${ADMIN_TOKEN:?}" "${DEVICE_SALT:?}"
state="$PWD/deploy/state"
port=8798

(cd web && npm ci --include=dev --no-audit --no-fund && npm run build)
(cd worker && npm ci --include=dev --no-audit --no-fund)
rm -rf "$state"
(cd worker && npx wrangler d1 migrations apply scrollxiv --local --persist-to "$state")
node deploy/server.mjs --build

PORT=$port node deploy/server.mjs &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
for _ in $(seq 60); do curl -fs "localhost:$port/api/health" >/dev/null && break; sleep 1; done
export SCROLLXIV_API="http://localhost:$port"
node worker/scripts/seed.ts
node scripts/load-demo.ts
curl -fsS "$SCROLLXIV_API/api/health"
kill "$pid" && wait "$pid" || true # closes the database files properly
