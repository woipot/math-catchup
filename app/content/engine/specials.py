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


def column(a,op,b):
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


def division(a,b):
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


def special(token,filled=False):
    value=token.strip('[]').strip()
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
        a,op,b=re.search(r"(\d+)\s*([+−×-])\s*(\d+)",value).groups()
        return column(int(a),op.replace('-','−'),int(b))
    if value.startswith("УГОЛОК"):
        a,b=map(int,re.search(r"(\d+)\s*:\s*(\d+)",value).groups())
        return division(a,b)
    raise ValueError("Unknown special element: " + token)
