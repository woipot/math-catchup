"""Tile every current site screenshot at legible size, including full-page tails."""
import hashlib
import json
from pathlib import Path
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[3]
QA=ROOT/'site/qa'
OUT=Path(__file__).resolve().parent/'site-review'
OUT.mkdir(exist_ok=True)
previews=[r['file'] for r in json.loads((QA/'preview-layout-results.json').read_text())]
previews += [f'preview-photo-rotate-{w}.png' for w in (390,1280)]
live=json.loads((QA/'e2e-result.json').read_text())['screenshots']
inventory=[]
for group,files in [('preview',previews),('live',live)]:
 for width in (390,1280):
    pieces=[]
    for name in files:
        if not name.endswith(f'-{width}.png'):continue
        path=QA/'screenshots'/name
        im=Image.open(path).convert('RGB')
        cut=1500 if width==390 else 1600
        for top in range(0,im.height,cut):
            piece=im.crop((0,top,im.width,min(top+cut,im.height)))
            if width==1280:piece=piece.resize((768,round(piece.height*.6)))
            pieces.append((name,top,piece,hashlib.sha256(path.read_bytes()).hexdigest()))
    columns=3 if width==390 else 2
    tw=400 if width==390 else 780
    th=1535 if width==390 else 995
    per=columns*2
    for start in range(0,len(pieces),per):
        batch=pieces[start:start+per]
        sheet=Image.new('RGB',(columns*tw,th*2),'#d0d5d9');draw=ImageDraw.Draw(sheet)
        members=[]
        for i,(name,top,piece,sha) in enumerate(batch):
            x=i%columns*tw;y=i//columns*th
            draw.text((x+4,y+6),f'{name} y={top}',fill='black');sheet.paste(piece,(x+4,y+28))
            members.append({'file':name,'top':top,'sha256':sha})
        name=f'{group}-{width}-{start//per+1:02}.jpg';sheet.save(OUT/name,quality=94)
        inventory.append({'sheet':name,'members':members})
(OUT/'inventory.json').write_text(json.dumps(inventory,indent=2))
print(f'{len(previews)} previews + {len(live)} live screenshots; {len(inventory)} sheets')
