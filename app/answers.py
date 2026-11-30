import json

def item_state(item, attempts):
    rows=sorted((a for a in attempts if a.item_id==item.id),key=lambda a:a.number)
    latest=rows[-1] if rows else None
    terminal=bool(latest and (latest.correct==1 or len(rows)>=2 or item.kind=='manual'))
    state={'count':len(rows),'correct':latest.correct if latest else None,'done':terminal,'value':json.loads(latest.value) if latest else [],'comment':latest.comment if latest else ''}
    if len(rows)>=2 and latest.correct==0 and item.kind!='manual': state['solution']=item.key or '; '.join(item.expected)
    return state
