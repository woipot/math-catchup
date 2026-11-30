#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
docker compose up -d --build
count=0
until curl --fail --silent http://localhost:8410/health >/dev/null; do
  count=$((count + 1))
  if [ "$count" -gt 60 ]; then docker compose logs --tail 80 site; exit 1; fi
  sleep 2
done
docker compose exec -T site python -m app.cli check-content
docker compose run --rm --no-deps site python -m pytest -q -p no:cacheprovider
if [ ! -f site/.local-test-credentials ]; then
  docker compose exec -T site python -m app.cli create-demo --credentials-file /data/.local-test-credentials
  docker compose cp site:/data/.local-test-credentials site/.local-test-credentials
  chmod 600 site/.local-test-credentials
fi
(cd site && npm ci --no-audit --no-fund)
CHROMIUM_EXECUTABLE=$(node site/qa/browser.cjs)
export CHROMIUM_EXECUTABLE
if [ -z "$CHROMIUM_EXECUTABLE" ]; then
  (cd site && npx playwright install chromium)
fi
node site/qa/e2e.cjs
printf '%s\n' 'QA passed. App remains running: http://localhost:8410'
