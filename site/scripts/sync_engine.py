"""Explicit snapshot update; never writes to the upstream PDF project."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

root=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser()
parser.add_argument('--engine',type=Path,default=root.parent/'_src/december')
args=parser.parse_args()
target=root/'app/content/engine'
manifest={}
for name in ['model.py','generators.py','specials.py','content_html.py']:
    source=args.engine/name
    data=source.read_bytes()
    (target/name).write_bytes(data)
    manifest[name]=hashlib.sha256(data).hexdigest()
(target/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
print('PDF engine snapshot updated. Run all content tests before release.')
