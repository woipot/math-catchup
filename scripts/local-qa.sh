#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
docker compose up -d --build
count=0
until curl --fail --silent http://localhost:8410/health >/dev/null; do
  count=$((count + 1))
  if [ "$count" -gt 60 ]; then docker compose logs --tail 80 app; exit 1; fi
  sleep 2
done
docker compose exec -T app python -m app.cli check-content
docker compose exec -T app python -m pytest -q
if [ ! -f .local-test-credentials ]; then
  docker compose exec -T app python -m app.cli create-demo --credentials-file /data/.local-test-credentials
  docker compose cp app:/data/.local-test-credentials .local-test-credentials
  chmod 600 .local-test-credentials
fi
npm install --no-audit --no-fund
npx playwright install chromium
npm run qa:e2e
printf '%s\n' 'QA passed. App remains running: http://localhost:8410'
