#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
: "${1:?Usage: site/scripts/restore.sh /data/backups/math-YYYY-MM-DD.sqlite3}"
docker compose stop site bot
docker compose run --rm --no-deps site python -m app.cli restore "$1"
docker compose up -d site bot
