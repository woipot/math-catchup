"""Inventory current PDFs, rasterize every page and select required visual checks.

This prepares a review queue; it never claims that images have been viewed.
Run with the PDF virtualenv from the repository root after Docker builds.
"""
import hashlib
import json
from pathlib import Path
import re
import sys
import pypdfium2 as pdfium
from PIL import Image,ImageOps,ImageDraw

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from build import audit_student_text
from model import read_week


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    protected=json.loads((HERE.parent/'source-v3-sha256.json').read_text())
    assert all(sha(ROOT/name)==digest for name,digest in protected.items()),'Protected source changed'
    expected=json.loads((ROOT/'docker/pdf/expected-pages.json').read_text())
    output=HERE/'v3';output.mkdir(exist_ok=True)
    inventory=[];review=[];audits=[];layouts=[]
    for n in range(1,5):
        weekdir=HERE/f'week{n}'
        report=json.loads((weekdir/'report.json').read_text());audits.append(report['audit'])
        if 'holiday_audit' in report:audits.append(report['holiday_audit'])
        assert report['source_sha256']==protected[f'2026-12_Декабрь/Неделя_{n}_содержание.md']
        for path in weekdir.glob('*-layout.json'):
            layout=json.loads(path.read_text());assert not layout['errors'],layout['errors']
            layouts.append({'file':str(path.relative_to(ROOT)),'layout':layout})
    # Include every table example, square table, segment and factor tree in both
    # the weekly and individual outputs, plus four complete representative days.
    full_days={f'Н{n}_Д{d}' for n,d in [(1,1),(2,1),(3,3),(4,1)]}
    for name,count in expected.items():
        path=ROOT/name;directory=output/'pages'/path.stem;directory.mkdir(parents=True,exist_ok=True)
        layout={}
        match=re.fullmatch(r'Неделя_(\d)_ученик',path.stem)
        if match:layout=json.loads((HERE/f'week{match[1]}'/'ученик-layout.json').read_text())
        elif '/Дни/' in name:layout=json.loads((HERE/'days'/(path.stem+'.json')).read_text())['layout']
        sample_pages={t['page'] for t in layout.get('checks',{}).get('tables',[]) if t['sample_rows']}
        with pdfium.PdfDocument(path) as pdf:
            assert len(pdf)==count,(name,len(pdf),count)
            pages=[]
            for index,page in enumerate(pdf):
                text=page.get_textpage().get_text_range()
                assert len(text.strip())>=90,(name,index+1,'nearly empty')
                if '2026-12_' in name and ('ученик' in path.stem or '/Дни/' in name):audit_student_text(text)
                png=directory/f'page-{index+1:02}.png';page.render(scale=1.5).to_pil().save(png)
                entry={'pdf':name,'page':index+1,'png':str(png.relative_to(ROOT))}
                pages.append(entry)
                if '2026-12_' in name and ('ученик' in path.stem or '/Дни/' in name):
                    reason=[]
                    if path.stem in full_days:reason.append('complete representative day')
                    if index+1 in sample_pages:reason.append('table example')
                    if 'на 5 меньше' in text:reason.append('segments')
                    if 'дерев' in text.lower():reason.append('factor tree')
                    if 'Таблица квадратов' in text:reason.append('square table')
                    if reason:review.append(entry|{'reason':reason})
            inventory.append({'pdf':name,'pages':len(pdf),'sha256':sha(path),'pngs':pages})
    totals={k:sum(a.get(k,0) for a in audits) for k in ('item_checks','equality_checks','generated_examples','worked_checks')}
    summary={'protected_sources_unchanged':True,'pdf_count':len(inventory),'page_count':sum(e['pages'] for e in inventory),'inventory':inventory,
             'audited_exercises':sum(len(a['exercises']) for a in audits),'audit_totals':totals,
             'discrepancies':[e for a in audits for e in a['discrepancies']],'review_queue':review,'layout_reports':layouts}
    (output/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
    font='/System/Library/Fonts/Supplemental/Arial.ttf'
    from PIL import ImageFont
    font=ImageFont.truetype(font,16) if Path(font).exists() else ImageFont.load_default()
    for old in output.glob('review-*.png'):old.unlink()
    for start in range(0,len(review),2):
        sheet=Image.new('RGB',(1600,1165),'#d9dfe2');draw=ImageDraw.Draw(sheet)
        for j,entry in enumerate(review[start:start+2]):
            png=ROOT/entry['png'];image=Image.open(png).convert('RGB')
            thumb=ImageOps.contain(image,(790,1115));sheet.paste(thumb,(j*800+5,45))
            draw.text((j*800+10,8),Path(entry['pdf']).stem+' · '+str(entry['page']),fill='black',font=font)
        sheet.save(output/f'review-{start//2+1:02}.png')
    print(json.dumps({k:summary[k] for k in ('pdf_count','page_count','audited_exercises','audit_totals','discrepancies')},ensure_ascii=False))
    print(f'Prepared {len(review)} page images in {(len(review)+1)//2} review sheets; visual review still required.')


if __name__=='__main__':main()
