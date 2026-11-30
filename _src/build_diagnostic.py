#!/usr/bin/env python3
"""Build the diagnostic student/tutor sheets; --render rasterizes every page."""
from pathlib import Path
import argparse, hashlib, html, json, re, sys
from fractions import Fraction
ROOT=Path(__file__).resolve().parent.parent
SOURCE=ROOT/'Диагностика/Диагностика_содержание.md'
QA=ROOT/'_src/diagnostic_qa'
sys.path.insert(0,str(ROOT/'_src/december'))
from verify import calc, numbers

def read():
    text=SOURCE.read_text(); blocks={}
    for heading,body in re.findall(r'^## ([^\n]+)\n(.*?)(?=^## |\Z)',text,re.M|re.S):
        m=re.match(r'Блок ([АБВГД])\.',heading)
        if m:
            question,answer=body.strip().split('\nОтвет:',1)
            blocks[m[1]]={'heading':heading,'question':question,'answer':answer.split('\n')[0].strip()}
        elif heading.startswith('Как читать'): interpretation=body.strip()
    return text,blocks,interpretation

def audit(blocks):
    evidence=[]
    a=blocks['А']; examples=re.split(r'[,;]\s*',next(v for v in a['question'].splitlines() if v.startswith('6 · 7')).rstrip('.'))
    expected=[calc(e) for e in examples]; assert len(examples)==16 and numbers(a['answer'])==expected
    evidence.append({'block':'А','computed':list(map(str,expected))})
    # Item labels are removed before extracting the six requested quantities.
    b=re.sub(r'\d+\)\s*','',blocks['Б']['answer'])
    expected=[calc(e) for e in ['3*1000+5*10','4370//10','5208//100','(487+5)//10*10','(487+50)//100*100','1/2']]
    assert numbers(b)==expected and Fraction(1,2)>Fraction(1,4)
    evidence.append({'block':'Б','computed':list(map(str,expected))})
    v=blocks['В']['answer']; products=['6 · 2','2 · 2 · 3 · 3','4 · 15']
    assert 'множители; произведение' in v and all(p in v for p in products)
    assert calc('20+4')==calc('4*6')==24 and '20 + 4; 4 · 6' in v
    buses=(298+42-1)//42; stamps=20-5
    assert f'{buses} автобусов' in v and f'{stamps} марок' in v and all(w in v for w in ['умножение','округлить вверх','вычитание','любая'])
    evidence.append({'block':'В','computed':[str(calc(p)) for p in products]+['24',str(437*28),str(buses),str(stamps),str(48//6)],'rubric':'Сюжет ученика проверяет репетитор.'})
    g=blocks['Г']; questions=re.findall(r'\d+\)\s*(.*?)(?=\d+\)|\Z)',g['question'],re.S)
    expected=[calc(re.match(r'[\d ·:−]+',q)[0]) for q in questions]
    assert list(map(calc,re.findall(r'\d+\)\s*(\d+)',g['answer'])))==expected
    evidence.append({'block':'Г','computed':list(map(str,expected))})
    expected=[Fraction(1,2)+Fraction(1,4),max(Fraction(2,3),Fraction(3,4)),calc('0.3+0.25'),-3+5,-4-2,15-7,21//3]
    fractions={'½':Fraction(1,2),'¼':Fraction(1,4),'¾':Fraction(3,4),'⅔':Fraction(2,3)}
    raw=re.sub(r'\d+\)\s*','',blocks['Д']['answer'])
    actual=[fractions[v] if v in fractions else calc(v) for v in re.findall(r'[−-]?\d+(?:,\d+)?|[½¼¾⅔]',raw)]
    assert actual==expected
    assert expected==[Fraction(3,4),Fraction(3,4),calc('0.55'),2,-6,8,7]
    evidence.append({'block':'Д','computed':list(map(str,expected))})
    return examples,{'discrepancies':[],'blocks':evidence,'source_sha256':hashlib.sha256(SOURCE.read_bytes()).hexdigest()}

def main(render):
    try: import reportlab
    except ImportError:
        import os
        runtime=Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3.12'
        if runtime.is_file():os.execv(str(runtime),[str(runtime),str(Path(__file__).resolve()),*sys.argv[1:]])
        raise
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,PageBreak,KeepTogether,Flowable
    from pypdf import PdfReader
    import os
    font_dir=Path(os.getenv('PDF_FONT_DIR','/System/Library/Fonts/Supplemental'))
    for name,file,linux in [('Arial','Arial.ttf','LiberationSans-Regular.ttf'),('Arial-Bold','Arial Bold.ttf','LiberationSans-Bold.ttf')]:
        pdfmetrics.registerFont(TTFont(name,str(font_dir/(linux if os.getenv('PDF_FONT_DIR') else file))))
    pdfmetrics.registerFontFamily('Arial',normal='Arial',bold='Arial-Bold',italic='Arial',boldItalic='Arial-Bold')
    source,blocks,interpretation=read();examples,report=audit(blocks)
    style=ParagraphStyle('body',fontName='Arial',fontSize=10.5,leading=14,spaceAfter=5)
    small=ParagraphStyle('small',parent=style,fontSize=9,leading=11.5,spaceAfter=4)
    title=ParagraphStyle('title',parent=style,fontName='Arial-Bold',fontSize=18,leading=22,spaceAfter=9)
    heading=ParagraphStyle('heading',parent=style,fontName='Arial-Bold',fontSize=12,leading=16,spaceBefore=9,spaceAfter=6)
    width=A4[0]-28*mm
    def para(text,st=style):return Paragraph(re.sub(r'\*\*(.+?)\*\*',r'<b>\1</b>',html.escape(text)).replace('\n','<br/>'),st)
    class Lines(Flowable):
        def __init__(self,count):super().__init__();self.width=width;self.height=count*17;self.count=count
        def draw(self):
            self.canv.setStrokeColor(colors.HexColor('#b6bdc2'));self.canv.setLineWidth(.4)
            for i in range(self.count):self.canv.line(0,self.height-(i+1)*17,self.width,self.height-(i+1)*17)
    def questions(letter,count=1):
        output=[para(blocks[letter]['heading'],heading)]
        items=re.findall(r'\d+\)\s*(.*?)(?=\d+\)|\Z)',blocks[letter]['question'],re.S)
        for n,item in enumerate(items,1):output.append(KeepTogether([para(f'{n}) '+item.strip()),Lines(3 if letter=='В' and n==4 else count),Spacer(1,5)]))
        return output
    def footer(canvas,doc):
        canvas.setFont('Arial',8);canvas.setFillColor(colors.HexColor('#60676c'));canvas.drawString(14*mm,8*mm,'Диагностика · без оценки');canvas.drawRightString(A4[0]-14*mm,8*mm,str(doc.page))
    student=[para('Диагностика · 20 минут',title),para('Имя: ____________________   Дата: ____________________'),para('Без калькулятора. Пиши ход решения. «Не знаю» — нормально.',small)]+questions('Б')+questions('В')+[PageBreak()]+questions('Г',2)+questions('Д')
    rows=[[para(v,small) for v in ['Пример','Сразу','Досчитывал','Ошибся','Что сказал']]]+[[para(e),'','','',''] for e in examples]
    table=Table(rows,colWidths=[width*v for v in [.19,.12,.19,.12,.38]],rowHeights=[25]+[24]*16,repeatRows=1)
    table.setStyle(TableStyle([('GRID',(0,0),(-1,-1),.5,colors.HexColor('#a0a8ae')),('BACKGROUND',(0,0),(-1,0),colors.HexColor('#eef1f3')),('VALIGN',(0,0),(-1,-1),'MIDDLE')]))
    tutor=[para('Диагностика · 20 минут',title),para('Лист репетитора · наблюдаем молча, это не оценка',small),para(blocks['А']['heading'],heading),table,Spacer(1,10),para('Ответы · Блок А',heading),para(blocks['А']['answer'],small),para('Личный список трудных фактов: все «досчитывал» и «ошибся», плюс обведённые клетки дня 1 недели 1.',small),Lines(2),PageBreak(),para('Ответы и чтение результата',title)]
    for letter in 'БВГД':tutor += [para(blocks[letter]['heading'].split(' (')[0],heading),para(blocks[letter]['answer'],small)]
    tutor.append(para('Как читать результат',heading))
    tutor.extend(para(line.removeprefix('- '),small) for line in interpretation.splitlines())
    QA.mkdir(exist_ok=True);report['outputs']=[]
    for name,story in [('ученик',student),('репетитор',tutor)]:
        path=SOURCE.parent/f'Диагностика_{name}.pdf'
        doc=SimpleDocTemplate(str(path),pagesize=A4,leftMargin=14*mm,rightMargin=14*mm,topMargin=13*mm,bottomMargin=14*mm,title='Диагностика · 20 минут')
        doc.build(story,onFirstPage=footer,onLaterPages=footer)
        pdf=PdfReader(path);assert 1<=len(pdf.pages)<=2
        text='\n'.join(page.extract_text() for page in pdf.pages)
        if name=='ученик':assert all(v not in text for v in ['Ответы','Блок А.','Как читать'])
        report['outputs'].append({'pdf':str(path.relative_to(ROOT)),'pages':len(pdf.pages)});print(str(path)+f': {len(pdf.pages)} pages')
        if render:
            from build import render_pdf
            render_pdf(path,QA/name)
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest()==report['source_sha256']
    (QA/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--render',action='store_true');args=parser.parse_args();main(args.render)
