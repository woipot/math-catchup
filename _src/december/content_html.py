"""Shared safe HTML for source prose, diagrams and tables (PDF and site)."""
import html
import re
try:
    from .model import math_markup, markdown_table
    from .specials import special
except ImportError:
    from model import math_markup, markdown_table
    from specials import special


def inline(text,filled=False,notebook=False):
    filled=filled or '(заполненный' in text
    text=re.sub(r'\s*\(заполненный[^)]*\)', '', text)
    text=text.replace('`','')
    # Physical lines replace the source placeholders; do not alter numerical text.
    pieces=re.split(r'(\[[^\]]+\])',text)
    result=[]
    for piece in pieces:
        if piece.startswith('['):
            result.append(special(piece,filled,notebook))
            continue
        piece=math_markup(html.escape(piece.replace('×','·')))
        piece=re.sub(r'\*\*(.+?)\*\*',r'<b>\1</b>',piece)
        piece=re.sub(r'(?<!\*)\*([^*]+)\*(?!\*)',r'<em>\1</em>',piece)
        piece=re.sub(r'([vS])([₀₁₂₃₄₅₆₇₈₉]+)',lambda m:m[1]+'<sub>'+m[2].translate(str.maketrans('₀₁₂₃₄₅₆₇₈₉','0123456789'))+'</sub>',piece)
        piece=re.sub(r'_{2,}\s*[·:=]\s*_{2,}(?:,\s*_{2,}\s*[·:=]\s*_{2,})+',r'<span class="answer-series">\g<0></span>',piece)
        piece=re.sub(r'_{2,}(?:\s*[·:=]\s*_{2,})+',r'<span class="answer-expression">\g<0></span>',piece)
        piece=re.sub(r'_{2,}',lambda m:'<span class="blank'+(' short' if len(m[0])==2 else ' long' if len(m[0])>=6 else '')+'"></span>',piece)
        for symbol,path,caption in [('✓','M2 7 L5 10 L12 2','верно'),('✗','M3 3 L11 11 M11 3 L3 11','неверно')]:
            mark=f'<svg class="math-mark" xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 14 14" role="img" aria-label="{caption}"><path d="{path}" fill="none" stroke="currentColor" stroke-width="1.7"/></svg>'
            piece=piece.replace(symbol,mark)
        result.append(piece)
    return ''.join(result)


def source_table(text):
    headers, rows = markdown_table(text)
    result = '<table class="source-table"><thead><tr>' + ''.join('<th scope="col">'+inline(c)+'</th>' for c in headers) + '</tr></thead><tbody>'
    for row in rows:
        sample = any('(образец)' in c.lower() for c in row)
        result += '<tr'+(' class="sample-row"' if sample else '')+'>'
        for cell in row:
            value = inline(re.sub(r'\s*\(образец\)', '', cell, flags=re.I))
            if '(образец)' in cell.lower():
                value += '<small class="sample-label">образец</small>'
            result += '<td'+(' class="answer-cell"' if not cell else '')+'>'+value+'</td>'
        result += '</tr>'
    return result + '</tbody></table>'


def prose(text, notebook=False):
    """Render source paragraphs, tables, examples and labelled writing space as blocks."""
    result=[]
    rows=text.splitlines()
    i=0
    while i<len(rows):
        line=rows[i].strip(); i+=1
        if not line: continue
        if line.startswith('|'):
            table=[line]
            while i<len(rows) and rows[i].strip().startswith('|'):
                table.append(rows[i]); i+=1
            result.append(source_table('\n'.join(table)))
        elif line.startswith(('Образец:', 'Образец проверки:')):
            caption,value=line.split(':',1)
            result.append('<div class="worked-sample"><b>'+caption+':</b> '+inline(value.strip(),notebook=notebook)+'</div>')
        elif line.startswith('Решение:'):
            result.append('<div class="solution"><b>Решение:</b>'+inline(line.split(':',1)[1].strip(),notebook=notebook)+'</div>')
        elif line.startswith('· '):
            bullets=[line[2:]]
            while i<len(rows) and rows[i].startswith('· '):
                bullets.append(rows[i][2:]); i+=1
            result.append('<ul class="theory-list">'+''.join('<li>'+inline(b)+'</li>' for b in bullets)+'</ul>')
        elif re.match(r'`?\[ТОЧКИ[^\]]+\]`?',line):
            token=re.match(r'`?(\[ТОЧКИ[^\]]+\])`?\s*(.*)',line)
            result.append('<figure class="theory-figure">'+special(token[1])+'<figcaption>'+inline(token[2])+'</figcaption></figure>')
        elif re.match(r'`?\[',line):
            result.append(inline(line,notebook=notebook))
        else:
            result.append('<p>'+inline(line,notebook=notebook)+'</p>')
    return ''.join(result)


def theory(block):
    return '<div class="theory-topic">'+('<h3>'+inline(block.label)+'</h3>' if block.label else '')+prose(block.text)+'</div>'


def student_text(text):
    # Editorial layout hints belong in the renderer, never on the student's sheet.
    text=re.sub(r'\([^()]*\b(?:пропуска-строки|сетка 4 колонки|клетчатые места|на пункт)[^()]*\)', '', text)
    return text
