#!/bin/sh
set -eu
if [ "$#" -ne 1 ]; then
  echo 'Usage: scripts/restore.sh /data/backups/math-YYYY-MM-DD.sqlite3' >&2
  exit 2
fi
docker compose stop app
docker compose run --rm --no-deps app python -m app.cli restore "$1"
docker compose up -d app
