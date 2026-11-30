"""Print-sharp notebook diagrams; special elements contain no raster assets."""
import html
import re


def svg(width, height, body):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">{body}</svg>'


def label(x,y,text,size=14,anchor="middle"):
    return f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-family="Arial, sans-serif" font-size="{size}" fill="#202020">{html.escape(str(text))}</text>'


def line(x1,y1,x2,y2,color="#333",width=1):
    return f'<path d="M{x1} {y1} H{x2}" stroke="{color}" stroke-width="{width}"/>' if y1==y2 else f'<path d="M{x1} {y1} L{x2} {y2}" stroke="{color}" stroke-width="{width}"/>'


def grid(cols,rows,cell=22):
    return ''.join(line(x*cell,0,x*cell,rows*cell,"#cdd0d2",.7) for x in range(cols+1))+''.join(line(0,y*cell,cols*cell,y*cell,"#cdd0d2",.7) for y in range(rows+1))


def dots(r,c):
    return svg(c*16+8,r*16+8,''.join(f'<circle cx="{12+x*16}" cy="{12+y*16}" r="4" fill="#242424"/>' for y in range(r) for x in range(c)))


def rectangle(a,p,q,filled=False):
    w1,w2=max(40,round(215*p/(p+q))),max(40,round(215*q/(p+q)))
    x,y,h=27,27,44
    body=f'<rect x="{x}" y="{y}" width="{w1+w2}" height="{h}" fill="#f1f4f5" stroke="#50585d"/>'
    body+=line(x+w1,y,x+w1,y+h)
    body+=label(x+w1/2,18,p)+label(x+w1+w2/2,18,q)+label(12,y+h/2+5,a)
    for center,result,width in ((x+w1/2,a*p,w1),(x+w1+w2/2,a*q,w2)):
        body+=label(center,y+h/2+5,result) if filled else line(center-min(29,width/2-6),y+h/2+6,center+min(29,width/2-6),y+h/2+6,"#687178")
    formula=f'{a} · ({p} + {q}) = '+(f'{a*p} + {a*q} = {a*(p+q)}' if filled else '___ + ___ = ___')
    return '<div class="rectangle">'+svg(x+w1+w2+5,y+h+5,body)+f'<div class="formula">{formula}</div></div>'


def multiplication_table(filled=False):
    rows=['<table class="multiplication-table"><thead><tr><th>·</th>']
    rows += [f'<th>{n}</th>' for n in range(2,10)]
    rows.append('</tr></thead><tbody>')
    for a in range(2,10):
        rows.append(f'<tr><th>{a}</th>'+''.join(f'<td>{a*b if filled else ""}</td>' for b in range(2,10))+'</tr>')
    return ''.join(rows)+'</tbody></table>'


def column(a,op,b,filled=False,notebook=False):
    if filled or notebook:
        return notebook_column(a,op,b,filled)
    cols=max(len(str(a)),len(str(b)))+2
    result_rows=3 if op=="×" and len(str(b))>1 else 1
    rows=2+result_rows
    body=grid(cols,rows)
    for row,number in enumerate((a,b)):
        for j,ch in enumerate(str(number)[::-1]):
            body+=label((cols-1-j)*22+11,row*22+16,ch,16)
    body+=label(11,38,"·" if op=="×" else op,17)
    body+=line(2,44,cols*22-1,44,"#222",1.5)
    return '<div class="notebook"><div class="mental">В уме: <span class="blank"></span></div>'+svg(cols*22+1,rows*22+1,body)+'</div>'


def division(a,b,filled=False,notebook=False):
    if filled or notebook:
        return notebook_division(a,b,filled)
    if b==0: raise ValueError("Division by zero in an уголок")
    digits=len(str(a//b))
    dividend_cols=len(str(a))
    right_cols=max(len(str(b)),digits)+1
    cols=dividend_cols+right_cols
    rows=1+2*digits+1
    body=grid(cols,rows)
    for j,ch in enumerate(str(a)): body+=label(j*22+11,16,ch,16)
    for j,ch in enumerate(str(b)): body+=label((dividend_cols+j)*22+11,16,ch,16)
    body+=line(dividend_cols*22,0,dividend_cols*22,44,"#222",1.5)
    body+=line(dividend_cols*22,22,cols*22,22,"#222",1.5)
    return '<div class="notebook"><div class="mental">В уме: <span class="blank"></span></div>'+svg(cols*22+1,rows*22+1,body)+'</div>'


def notebook_column(a,op,b,filled=False):
    """A cell for each digit, including carries, partial products and result."""
    blank = isinstance(a, str) and '_' in a
    a = 0 if blank else int(a)
    b = int(b)
    two = op == '×' and b >= 10
    result = a+b if op == '+' else a-b if op == '−' else a*b
    cols = max(len(str(a)), len(str(b)), len(str(result))) + 1
    mental_rows = 2 if filled and two else 1
    first = mental_rows
    rows = mental_rows + (5 if two else 3)
    body = grid(cols, rows)
    def number(value,row,shift=0,size=16):
        return ''.join(label((cols-1-shift-j)*22+11,row*22+16,ch,size) for j,ch in enumerate(str(value)[::-1]))
    if not blank: body += number(a,first)
    body += number(b,first+1) + label(11,(first+1)*22+16,'·' if op=='×' else op,17)
    body += line(2,(first+2)*22,cols*22-1,(first+2)*22,'#222',1.5)
    if two:
        body += line(2,(first+4)*22,cols*22-1,(first+4)*22,'#222',1.5)
    if filled:
        if two:
            body += number(a*(b%10),first+2) + number(a*(b//10),first+3,1)
            body += label(11,(first+3)*22+16,'+',16) + number(result,first+4)
        else:
            body += number(result,first+2)
        ad = [int(c) for c in str(a)[::-1]]
        bd = [int(c) for c in str(b)[::-1]]
        if op == '+':
            carry=0
            for j in range(max(len(ad),len(bd))):
                carry=((ad[j] if j<len(ad) else 0)+(bd[j] if j<len(bd) else 0)+carry)//10
                if carry: body += label((cols-2-j)*22+11,14,carry,10)
        elif op == '−':
            changed=list(ad)
            for j in range(len(ad)):
                lower=bd[j] if j<len(bd) else 0
                if changed[j]<lower:
                    k=j+1
                    while changed[k]==0:
                        changed[k]=9
                        k+=1
                    changed[k]-=1
                    changed[j]+=10
            for j,(old,new) in enumerate(zip(ad,changed)):
                if old!=new:
                    x=(cols-1-j)*22
                    body += label(x+11,14,new,10)+line(x+5,first*22+18,x+17,first*22+4,'#777',.8)
        else:
            for mr,multiplier in enumerate((b%10,b//10) if two else (b,)):
                carry=0
                if two: body += label(11,mr*22+14,'·'+str(multiplier),9)
                for j,digit in enumerate(ad[:-1]):
                    carry=(digit*multiplier+carry)//10
                    if carry: body += label((cols-2-j)*22+11,mr*22+14,carry,10)
    return '<div class="notebook cell-notebook">'+svg(cols*22+1,rows*22+1,body)+'</div>'


def notebook_division(a,b,filled=False):
    if b<=0: raise ValueError('Division by zero in an уголок')
    quotient,remainder=divmod(a,b)
    left=len(str(a))+1  # one cell for the subtraction sign
    right=max(len(str(b)),len(str(quotient)))
    rows=2*len(str(quotient))+2
    body=grid(left+right,rows)
    def digits(value,row,end):
        return ''.join(label((end-j)*22+11,row*22+16,ch,16) for j,ch in enumerate(str(value)[::-1]))
    body+=digits(a,0,left-1)+digits(b,0,left+len(str(b))-1)
    body+=line(left*22,0,left*22,44,'#222',1.6)+line(left*22,22,(left+right)*22,22,'#222',1.6)
    if filled:
        body+=digits(quotient,1,left+len(str(quotient))-1)
        source=str(a)
        end=1
        while end<len(source) and int(source[:end])<b: end+=1
        partial=int(source[:end])
        row=1
        quotient_digits=[]
        while True:
            digit,rest=divmod(partial,b)
            quotient_digits.append(str(digit))
            product=digit*b
            body+=digits(product,row,end)
            start=end-len(str(partial))+1
            body+=label((start-1)*22+11,row*22+16,'−',15)
            body+=line(start*22,row*22+22,(end+1)*22,row*22+22,'#222',1.2)
            if end==len(source):
                body+=digits(rest,row+1,end)
                assert rest==remainder
                break
            partial=rest*10+int(source[end])
            end+=1
            body+=digits(partial,row+1,end)
            row+=2
        assert ''.join(quotient_digits)==str(quotient)
    return '<div class="notebook cell-notebook">'+svg((left+right)*22+1,rows*22+1,body)+'</div>'


def work_table(headers,rows,cls=''):
    return '<table class="work-table '+cls+'"><thead><tr>'+''.join('<th>'+html.escape(str(h))+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table>'


def square_grid(rows, columns):
    size=24
    paths=''.join(f'<path d="M {x*size} 0 V {rows*size}"/>' for x in range(columns+1))
    paths+=''.join(f'<path d="M 0 {y*size} H {columns*size}"/>' for y in range(rows+1))
    return f'<svg class="square-grid" xmlns="http://www.w3.org/2000/svg" width="{columns*size+2}" height="{rows*size+2}" viewBox="-1 -1 {columns*size+2} {rows*size+2}" role="img" aria-label="Сетка {rows} на {columns}"><g fill="none" stroke="#667078" stroke-width="1">{paths}</g></svg>'


def segments(value):
    entries=[]
    for entry in value.removeprefix('ОТРЕЗКИ').strip().split(';'):
        match=re.fullmatch(r'\s*([^:]+):\s*(\d+(?:[,.]\d+)?)\s*(?:\(([^)]+)\))?\s*',entry)
        if not match: raise ValueError('Malformed segment: '+entry)
        entries.append((match[1].strip(),float(match[2].replace(',','.')),match[3] or ''))
    if len(entries)!=2 or min(e[1] for e in entries)<=0: raise ValueError('Two positive segments required')
    maximum=max(e[1] for e in entries)
    x=85; length=280; body=''
    short=min(e[1] for e in entries)/maximum*length
    caption=next((e[2] for e in entries if e[2]),'')
    if caption:
        body+=f'<path d="M{x+short} 39 V31 H{x+length} V39" fill="none" stroke="#596773" stroke-dasharray="3 2"/>'
        body+=label(x+(short+length)/2,21,caption,12)
    for i,(name,number,_) in enumerate(entries):
        y=49+i*44; width=number/maximum*length
        body+=label(x-12,y+16,name,14,'end')
        body+=f'<rect class="segment-bar" x="{x}" y="{y}" width="{width}" height="23" fill="#dce4e9" stroke="#46535e"/>'
        body+=label(x+width+12,y+16,format(number,'g'),14,'start')
    return svg(420,130,body).replace('role="img"','role="img" aria-label="'+html.escape(value,quote=True)+'"')


def special(token,filled=False,notebook=False):
    cells=re.fullmatch(r'\[КЛЕТКИ (\d+)×(\d+)\]',token)
    if cells: return square_grid(*map(int,cells.groups()))
    value=token.strip('[]').strip()
    if value.startswith('ОТРЕЗКИ'):
        return segments(value)
    if value.startswith("ТОЧКИ"):
        r,c=map(int,re.search(r"(\d+)\s*[×xх]\s*(\d+)",value).groups())
        return dots(r,c)
    if value.startswith("ПРЯМОУГОЛЬНИК"):
        a,p,q=map(int,re.search(r"(\d+)\s*[×·]\s*\((\d+)\s*\+\s*(\d+)\)",value).groups())
        return rectangle(a,p,q,filled)
    if value.startswith("ТАБЛИЦА"):
        return multiplication_table(filled)
    if value.startswith("ЛИНИИ"):
        n=int(re.search(r"\d+",value)[0])
        return '<div class="writing-lines">'+''.join('<div></div>' for _ in range(n))+'</div>'
    if value.startswith("СТОЛБИК"):
        a,op,b=re.search(r"(\d+|_+)\s*([+−×-])\s*(\d+)",value).groups()
        return column(a if '_' in a else int(a),op.replace('-','−'),int(b),filled,notebook)
    if value.startswith("УГОЛОК"):
        a,b=map(int,re.search(r"(\d+)\s*:\s*(\d+)",value).groups())
        return division(a,b,filled,notebook)
    raise ValueError("Unknown special element: " + token)
