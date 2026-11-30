import json

def solution_text(item):
    # parts() preserves punctuation separating labelled answers in the PDF source.
    # Clean it here too: saved review snapshots may contain the original key.
    key=item.key.rstrip(' ;.\t\r\n').lstrip()
    if key: return key
    values=[str(value).strip(' ;\t\r\n') for value in item.expected]
    if item.kind=='remainder' and len(values)==2:
        return f'{values[0]} (ост. {values[1]})'
    return ' и '.join(values)

def item_state(item, attempts):
    rows=sorted((a for a in attempts if a.item_id==item.id),key=lambda a:a.number)
    latest=rows[-1] if rows else None
    terminal=bool(latest and (latest.correct==1 or len(rows)>=2 or item.kind=='manual'))
    state={'count':len(rows),'correct':latest.correct if latest else None,'done':terminal,'value':json.loads(latest.value) if latest else [],'comment':latest.comment if latest else ''}
    if len(rows)>=2 and latest.correct==0 and item.kind!='manual': state['solution']=solution_text(item)
    return state
