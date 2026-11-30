#!/bin/sh
# Run after stopping the OLD app; never removes or modifies its volume.
set -eu
cd "$(dirname "$0")/.."
# Compose resolves DATA_PATH and creates the destination through this one-shot job.
docker volume inspect math_site_data >/dev/null
docker compose run --rm --no-deps --user 10001:10001 --entrypoint python \
  -v math_site_data:/old:ro site -c '
from pathlib import Path
import os, shutil, sqlite3, tempfile
src=Path("/old"); dst=Path("/data")
if any(dst.iterdir()): raise SystemExit("DATA_PATH must be empty; destination was not changed")
for p in src.iterdir():
    if p.name.startswith("math.sqlite3"): continue
    target=dst/p.name
    if p.is_dir(): shutil.copytree(p,target)
    else: shutil.copy2(p,target)
with tempfile.TemporaryDirectory(dir=dst,prefix=".migrate-") as temp:
    staging=Path(temp)
    for file in src.glob("math.sqlite3*"): shutil.copy2(file,staging/file.name)
    with sqlite3.connect(staging/"math.sqlite3") as old, sqlite3.connect(dst/"math.sqlite3") as new:
        old.backup(new)
        if new.execute("PRAGMA integrity_check").fetchone()[0]!="ok": raise SystemExit("integrity check failed")
        print("Migrated users:",new.execute("SELECT count(*) FROM users").fetchone()[0])
        photos=new.execute("SELECT filename FROM photos").fetchall()
        assert all((dst/"uploads"/name).is_file() for name, in photos)
        print("Photo files verified:",len(photos))
for p in [dst,*dst.rglob("*")]: os.chown(p,10001,10001)
'
