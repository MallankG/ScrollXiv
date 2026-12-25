#!/usr/bin/env bash
# Runs the finished app against the real Worker with a fresh local database.
# Needs web/ and worker/ installed, and web/ built.
set -euo pipefail
cd "$(dirname "$0")/.."
port="${PORT:-8799}"
state="$(mktemp -d)"
log="$state/worker.log"
export WRANGLER_SEND_METRICS=false CI=1

cleanup() { [ -n "${pid:-}" ] && kill -- "-$pid" 2>/dev/null || true; rm -rf "$state"; }
trap cleanup EXIT

[ -f worker/.dev.vars ] || cp worker/.dev.vars.example worker/.dev.vars
token="$(sed -n 's/^WORKER_TOKEN=//p' worker/.dev.vars | tr -d '"')"
admin="$(sed -n 's/^ADMIN_TOKEN=//p' worker/.dev.vars | tr -d '"')"

(cd worker && npx wrangler d1 migrations apply scrollxiv --local --persist-to "$state/db" >"$state/migrate.log" 2>&1) \
  || { cat "$state/migrate.log"; exit 1; }
set -m
(cd worker && exec npx wrangler dev --port "$port" --persist-to "$state/db") >"$log" 2>&1 &
pid=$!
set +m

base="http://localhost:$port"
for _ in $(seq 60); do curl -fs "$base/api/health" >/dev/null && break; sleep 1; done
curl -fsS "$base/api/health" >/dev/null || { cat "$log"; exit 1; }

(cd worker && npm run -s seed -- "$base" "$token")
SCROLLXIV_API="$base" WORKER_TOKEN="$token" ADMIN_TOKEN="$admin" node scripts/load-demo.ts
(cd web && BASE_URL="$base" ADMIN_TOKEN="$admin" npm run e2e:real)
