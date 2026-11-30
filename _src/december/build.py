#!/usr/bin/env python3
"""Build every registered week through Chrome, audit PDFs and rasterize all pages."""
import argparse
import hashlib
import html
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from dataclasses import replace

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent.parent
VENV=HERE.parent/'.venv'
# The shebang / system Python entry point also uses the shared project venv.
if __name__=='__main__' and not __import__('os').getenv('PDF_CONTAINER') and Path(sys.prefix).resolve()!=VENV.resolve():
    import os
    python=VENV/'bin/python'
    if not python.exists(): raise SystemExit('Create _src/.venv and install requirements.txt first.')
    os.execv(str(python),[str(python),str(Path(__file__).resolve()),*sys.argv[1:]])

from model import read_week
from render import document,student_body,answers_body
from verify import verify_week

CHROME=Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')


def select_browser():
    """Use configured Chrome as-is; never add sandbox-bypass flags."""
    import os
    extra=['--no-sandbox'] if os.environ.get('PDF_CONTAINER')=='1' else []
    return Path(os.environ.get('CHROME_BIN',os.environ.get('DECEMBER_CHROME',str(CHROME)))),extra


def load_config(path):
    spec=importlib.util.spec_from_file_location(path.stem,path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.WEEK


def chrome(html_path,pdf_path=None):
    browser,extra=select_browser()
    if not browser.exists(): raise RuntimeError('Chrome executable missing: '+str(browser))
    with tempfile.TemporaryDirectory(prefix='december-chrome-') as profile:
        cmd=[str(browser),*extra,'--headless','--disable-gpu','--no-pdf-header-footer',
             '--no-first-run','--no-default-browser-check','--disable-background-networking',
             '--disable-extensions','--disable-breakpad','--disable-crash-reporter',
             '--user-data-dir='+profile,'--crash-dumps-dir='+profile,
             '--allow-file-access-from-files','--virtual-time-budget=1500',
             '--print-to-pdf='+str(pdf_path) if pdf_path else '--dump-dom',html_path.as_uri()]
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=60)
        if result.returncode:
            raise RuntimeError('Chrome exited '+str(result.returncode)+'\n'+result.stderr[-5000:])
        return result.stdout


def render_pdf(pdf_path,output_dir):
    import pypdfium2 as pdfium
    output_dir.mkdir(parents=True,exist_ok=True)
    for old in output_dir.glob('page-*.png'): old.unlink()
    pages=[]
    with pdfium.PdfDocument(pdf_path) as pdf:
        for index in range(len(pdf)):
            page=pdf[index]
            if abs(page.get_width()-595.28)>2 or abs(page.get_height()-841.89)>2:
                raise ValueError('Expected A4 portrait page')
            textpage=page.get_textpage()
            text=textpage.get_text_range()
            if len(text.strip())<90: raise ValueError('Empty or almost empty PDF page '+str(index+1))
            bitmap=page.render(scale=1.7)
            target=output_dir/f'page-{index+1:02}.png'
            bitmap.to_pil().save(target)
            pages.append({'number':index+1,'text':text,'png':str(target.relative_to(ROOT))})
            textpage.close(); bitmap.close(); page.close()
    return pages


def build(config,html_only=False):
    source=(ROOT/config['source']).resolve()
    before=hashlib.sha256(source.read_bytes()).hexdigest()
    week=read_week(source,config['number'])
    answers,audit=verify_week(week,config)
    holiday_week=holiday_config=holiday_audit=None
    if week.holidays:
        holiday_week=replace(week,title='Каникулы · '+week.holiday_dates,dates=week.holiday_dates or week.dates,days=week.holidays,holidays=[])
        holiday_config=config['holiday_config']
        holiday_answers,holiday_audit=verify_week(holiday_week,holiday_config)
        answers.update({('h'+str(d),t):v for (d,t),v in holiday_answers.items()})
    artifacts=HERE/'artifacts'
    artifacts.mkdir(exist_ok=True)
    report={'week':week.number,'source_sha256':before,'browser':str(select_browser()[0]),'audit':audit,'outputs':{},'html_only':html_only}
    if holiday_audit: report['holiday_audit']=holiday_audit
    outputs=[('ученик',student_body(week,config),week,config),('ответы',answers_body(week,config,answers),week,config)]
    if holiday_week: outputs.append(('каникулы',student_body(holiday_week,holiday_config),holiday_week,holiday_config))
    for kind,body,render_week,render_config in outputs:
        stem='Каникулы_ученик' if kind=='каникулы' else f'Неделя_{week.number}_{kind}'
        html_path=artifacts/(stem+'.html')
        html_path.write_text(document(render_week,body,render_config),encoding='utf-8')
        if html_only:
            print('HTML prepared: '+str(html_path.relative_to(ROOT)),flush=True)
            continue
        dom=chrome(html_path)
        match=re.search(r'<pre id="layout-report">(.*?)</pre>',dom,re.S)
        if not match: raise ValueError('Chrome did not return layout audit')
        layout=json.loads(html.unescape(match[1]))
        layout_path=HERE/'qa'/f'week{week.number}'/(kind+'-layout.json')
        layout_path.parent.mkdir(parents=True,exist_ok=True)
        layout_path.write_text(json.dumps(layout,ensure_ascii=False,indent=2),encoding='utf-8')
        if layout['errors']: raise ValueError('Layout errors: '+json.dumps(layout['errors'],ensure_ascii=False))
        if kind=='ответы' and not 1<=len(layout['pages'])<=3:
            raise ValueError('Answer PDF must have 1–3 pages')
        pdf_path=source.parent/(stem+'.pdf')
        pending=pdf_path.with_name("."+stem+".pending.pdf")
        chrome(html_path,pending)
        pending.replace(pdf_path)
        if not pdf_path.exists() or pdf_path.stat().st_size<1000: raise ValueError('Chrome did not produce PDF')
        pages=render_pdf(pdf_path,HERE/'qa'/f'week{week.number}'/kind)
        if len(pages)!=len(layout['pages']): raise ValueError('HTML / PDF page count differs')
        text='\n'.join(p['text'] for p in pages)
        if kind in ('ученик','каникулы'):
            if 'Репетитору' in text or 'Исходный ответ' in text: raise ValueError('Teacher-only content in student PDF')
            if (kind=='ученик' and 'Правило' not in text) or 'Начал:' not in text: raise ValueError('Missing student text')
            for d in render_week.days:
                count=sum(p.get('day')==str(d.number) for p in layout['pages'])
                if not (count==1 if kind=='каникулы' else 2<=count<=3): raise ValueError('Wrong day page count')
                expected=[b.number for s in d.sections for b in s.blocks if b.kind=='task']
                actual=[n for p in layout['pages'] if p.get('day')==str(d.number) for n in p['tasks']]
                if actual!=expected: raise ValueError('Missing, duplicated or reordered exercise in student PDF')
        else:
            for d in week.days:
                if f'Репетитору (день {d.number})' not in text: raise ValueError('Missing tutor note')
            if holiday_week:
                if 'Репетитору (каникулы)' not in text: raise ValueError('Missing holiday tutor note')
                for d in holiday_week.days:
                    if f'Каникулы · День {d.number}' not in text: raise ValueError('Missing holiday answers')
        report['outputs'][kind]={'pdf':str(pdf_path.relative_to(ROOT)),'page_count':len(pages),'layout':layout['pages'],'pages':pages}
        print(f'{stem}.pdf: {len(pages)} pages; all pages rendered to PNG',flush=True)
    if hashlib.sha256(source.read_bytes()).hexdigest()!=before: raise ValueError('Source content changed during build')
    report_path=HERE/'qa'/f'week{week.number}'/('prepared-v2.json' if html_only else 'report.json')
    report_path.parent.mkdir(parents=True,exist_ok=True)
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'Checked {audit["item_checks"]} computed records, {audit["equality_checks"]} equalities, {audit["generated_examples"]} generated examples; discrepancies: {len(audit["discrepancies"])}',flush=True)
    for discrepancy in audit['discrepancies']: print(json.dumps(discrepancy,ensure_ascii=False),flush=True)


def build_days(config,html_only=False):
    """Render the same day units/seed/layout as the weekly student PDF, no cover."""
    source=(ROOT/config['source']).resolve()
    before=hashlib.sha256(source.read_bytes()).hexdigest()
    week=read_week(source,config['number'])
    _,audit=verify_week(week,config)
    jobs=[(day,config) for day in week.days]
    jobs.extend((day,config['holiday_config']) for day in week.holidays)
    output=source.parent/'Дни'; output.mkdir(exist_ok=True)
    qa=HERE/'qa'/'days'; qa.mkdir(parents=True,exist_ok=True)
    artifacts=HERE/'artifacts'/'days'; artifacts.mkdir(parents=True,exist_ok=True)
    for day,layout_config in jobs:
        single=replace(week,days=[day],holidays=[])
        settings={**layout_config,'day_only':True}
        name=f'К_Д{day.number}' if day.holiday else f'Н{week.number}_Д{day.number}'
        html_path=artifacts/(name+'.html')
        html_path.write_text(document(single,student_body(single,settings),settings),encoding='utf-8')
        if html_only:
            print('HTML prepared: '+str(html_path.relative_to(ROOT)),flush=True)
            continue
        dom=chrome(html_path)
        match=re.search(r'<pre id="layout-report">(.*?)</pre>',dom,re.S)
        if not match: raise ValueError('Chrome did not return day layout audit')
        layout=json.loads(html.unescape(match[1]))
        if layout['errors']: raise ValueError(name+': '+json.dumps(layout['errors'],ensure_ascii=False))
        expected=[b.number for s in day.sections for b in s.blocks if b.kind=='task']
        actual=[n for p in layout['pages'] for n in p['tasks']]
        if actual!=expected: raise ValueError(name+': missing, duplicated or reordered task')
        path=output/(name+'.pdf'); chrome(html_path,path)
        pages=render_pdf(path,qa/name)
        if len(pages)!=len(layout['pages']): raise ValueError(name+': HTML / PDF page count differs')
        text='\n'.join(p['text'] for p in pages)
        if 'Репетитору' in text or 'Исходный ответ' in text: raise ValueError('Teacher text in day PDF')
        if 'Начал:' not in text or 'Сегодня было:' not in text: raise ValueError('Day header or assessment missing')
        (qa/(name+'.json')).write_text(json.dumps({'source_sha256':before,'layout':layout,'pages':pages,'audit':audit},ensure_ascii=False,indent=2),encoding='utf-8')
        print(f'Дни/{name}.pdf: {len(pages)} pages; all tasks preserved, no cover',flush=True)
    (qa/f'week{week.number}-prepared.json').write_text(json.dumps({'source_sha256':before,'html_only':html_only,'audit':audit,'days':len(jobs)},ensure_ascii=False,indent=2),encoding='utf-8')
    if hashlib.sha256(source.read_bytes()).hexdigest()!=before: raise ValueError('Source content changed during day build')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--week',type=int,help='number of a registered data/weekN.py file')
    group.add_argument('--all',action='store_true',help='build every data/week*.py registration')
    group.add_argument('--days',action='store_true',help='build student PDF for every day, without week covers')
    parser.add_argument('--html-only',action='store_true',help='audit all answers and prepare every HTML without running Chrome')
    args=parser.parse_args()
    configs=[load_config(p) for p in sorted((HERE/'data').glob('week*.py'))]
    if not args.all and not args.days: configs=[c for c in configs if c['number']==args.week]
    if not configs: parser.error('No matching week data registered')
    for config in sorted(configs,key=lambda c:c['number']):
        if not args.days: build(config,args.html_only)
        if args.days or args.all: build_days(config,args.html_only)


if __name__=='__main__':
    try: main()
    except Exception as exc:
        print('BUILD FAILED: '+str(exc),file=sys.stderr)
        raise SystemExit(1)
