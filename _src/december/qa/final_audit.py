"""Inventory v2 builds without accepting stale PDFs or inventing visual review.

Run after the builds; --require-pdfs fails if any current output is missing.
Visual review records must be created only after direct inspection of the PNGs.
"""
import argparse, hashlib, importlib.util, json, re, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent))
from model import read_week


def main(require=False):
    outputs=[];audits=[];pending=[]
    for n in range(1,5):
        source=next((ROOT/'2026-12_Декабрь').glob(f'Неделя_{n}_содержание.md'));sha=hashlib.sha256(source.read_bytes()).hexdigest();week=read_week(source,n)
        folder=BASE/f'week{n}';prepared=json.loads((folder/'prepared-v2.json').read_text())
        assert prepared['source_sha256']==sha
        audits.append(prepared['audit'])
        if 'holiday_audit' in prepared:audits.append(prepared['holiday_audit'])
        report_path=folder/'report.json';built=json.loads(report_path.read_text()) if report_path.exists() else {}
        current=built.get('source_sha256')==sha and not built.get('html_only',False)
        for stem in [f'Неделя_{n}_ученик',f'Неделя_{n}_ответы']+(['Каникулы_ученик'] if week.holidays else []):
            kind='каникулы' if stem.startswith('Каникулы') else stem.rsplit('_',1)[1]
            entry=built.get('outputs',{}).get(kind,{}) if current else {}
            path=str(source.parent.relative_to(ROOT)/(stem+'.pdf'))
            outputs.append({'pdf':path,'page_count':entry.get('page_count'),'status':'built' if entry else 'pending Chrome / visual QA'})
        for day in week.days+week.holidays:
            stem=f'К_Д{day.number}' if day.holiday else f'Н{n}_Д{day.number}';path=str(source.parent.relative_to(ROOT)/'Дни'/(stem+'.pdf'))
            rp=BASE/'days'/(stem+'.json');dr=json.loads(rp.read_text()) if rp.exists() else {}
            pages=dr.get('pages',[]) if dr.get('source_sha256')==sha else []
            outputs.append({'pdf':path,'page_count':len(pages) or None,'status':'built' if pages else 'pending Chrome / visual QA'})
    diagnostic=json.loads((ROOT/'_src/diagnostic_qa/report.json').read_text())
    plan=json.loads((ROOT/'_src/year_plan_validation.json').read_text())
    assert diagnostic['source_sha256']==hashlib.sha256((ROOT/'Диагностика/Диагностика_содержание.md').read_bytes()).hexdigest()
    assert plan['source_sha256']==hashlib.sha256((ROOT/'План_на_год.md').read_bytes()).hexdigest()
    outputs += [{'pdf':e['pdf'],'page_count':e['pages'],'status':'built'} for e in diagnostic['outputs']]
    outputs.append({'pdf':'План_на_год.pdf','page_count':plan['page_count'],'status':'built'})
    protected=json.loads((BASE/'v2-protected-sha256.json').read_text());assert all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h for p,h in protected.items())
    summary={'protected_sources_unchanged':True,'outputs':outputs,'pending':[e['pdf'] for e in outputs if e['page_count'] is None],
        'audit_totals':{k:sum(a.get(k,0) for a in audits) for k in ('item_checks','equality_checks','generated_examples','worked_checks')},
        'audited_exercises':sum(len(a['exercises']) for a in audits),'diagnostic_audit':diagnostic,
        'discrepancies':[d for a in audits for d in a['discrepancies']],
        'visual_review':json.loads((BASE/'v2-visual-review.json').read_text()) if (BASE/'v2-visual-review.json').exists() else None}
    (BASE/'v2-summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
    print(json.dumps({k:summary[k] for k in ('audited_exercises','audit_totals','protected_sources_unchanged')},ensure_ascii=False))
    print(f'Built: {len(outputs)-len(summary["pending"])}; pending: {len(summary["pending"])}; discrepancies: {len(summary["discrepancies"])}')
    if require and summary['pending']:raise SystemExit('Current PDFs are incomplete; see v2-summary.json')
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--require-pdfs',action='store_true');args=parser.parse_args();main(args.require_pdfs)
