"""Local visual-review sheets, with a hash inventory of every source PNG."""
import hashlib
import json
from pathlib import Path
from PIL import Image, ImageDraw

ROOT=Path(__file__).resolve().parents[3]
QA=Path(__file__).resolve().parent
OUT=QA/'fullaccess-review'
OUT.mkdir(exist_ok=True)
groups={}
for n in range(1,5):
    for kind in ('ученик','ответы','каникулы'):
        paths=sorted((QA/f'week{n}'/kind).glob('page-*.png'))
        if paths:groups[f'week{n}-{kind}']=paths
groups['year-plan']=sorted((ROOT/'_src/year_plan_pages').glob('page-*.png'))
for kind in ('ученик','репетитор'):
    groups['diagnostic-'+kind]=sorted((ROOT/'_src/diagnostic_qa'/kind).glob('page-*.png'))
groups['days']=sorted((QA/'days').glob('*/page-*.png'))
inventory=[]
for group,paths in groups.items():
    for offset in range(0,len(paths),4):
        batch=paths[offset:offset+4]
        sheet=Image.new('RGB',(1800,2600),'#d0d5d9')
        draw=ImageDraw.Draw(sheet)
        members=[]
        for i,path in enumerate(batch):
            im=Image.open(path).convert('RGB')
            im.thumbnail((890,1258))
            x=(i%2)*900+(900-im.width)//2;y=(i//2)*1300+35
            draw.text((i%2*900+12,i//2*1300+10),str(path.relative_to(ROOT)),fill='black')
            sheet.paste(im,(x,y))
            members.append({'png':str(path.relative_to(ROOT)),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
        name=f'{group}-{offset//4+1:02}.jpg'
        sheet.save(OUT/name,quality=94)
        inventory.append({'sheet':name,'members':members})
(OUT/'inventory.json').write_text(json.dumps(inventory,ensure_ascii=False,indent=2))
print(f'{sum(len(r["members"]) for r in inventory)} pages in {len(inventory)} sheets')
