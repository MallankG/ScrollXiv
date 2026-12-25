#!/usr/bin/env bash
# Builds and starts the Render demo server exactly as Render does, then runs the app tests against it.
set -euo pipefail
cd "$(dirname "$0")/.."
export PORT="${PORT:-8797}" ADMIN_TOKEN=test-admin WORKER_TOKEN=test-worker DEVICE_SALT=test-salt
./deploy/render-build.sh
node deploy/server.mjs &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
base="http://localhost:$PORT"
for _ in $(seq 60); do curl -fs "$base/api/health" >/dev/null && break; sleep 1; done
(cd web && BASE_URL="$base" npm run e2e:real)
