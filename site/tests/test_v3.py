"""The v3 contract: source columns, equivalence, presentation and secrecy."""
from copy import deepcopy
import json
from sqlalchemy import select
from app.content import lookup,check,render_prose,Item
from app.content.engine.model import task_table
from app.lesson import lesson_sections
from app.db import Session,Review
from app.services import today
from .conftest import login_as


def item(tid,label='а'):
    return next(i for i in lookup()[1][tid][1].items if i.label==label)


def test_v3_complete_inventory():
    days,tasks,items=lookup()
    assert (len(days),len(tasks),len(items))==(28,185,1036)
    assert sum(bool(t.source_table) for _,t in tasks.values())==12
    assert sum(s['theory'] for d in days.values() for s in lesson_sections(d))==18
    for _,task in tasks.values():
        if not task.source_table:continue
        parsed=task_table(task.text)
        for source,row in zip(parsed['rows'],task.source_table['rows']):
            assert source['cells']==row['cells'] and source['blanks']==row['blanks']
            if row['sample']:assert not row['blanks'] and not row.get('item_id')
        assert sum(len(row['blanks']) for row in parsed['rows'])==sum(len(i.fields) for i in task.items)
        assert all(check(i,i.expected) is not False for i in task.items)


def test_table_preserves_first_and_middle_missing_cells():
    task=lookup()[1]['2026-12-w4-d2-t4'][1]
    rows={r['label']:r for r in task.source_table['rows'] if not r['sample']}
    assert rows['б']['cells']==['','3','210'] and rows['б']['blanks']==[0]
    assert rows['в']['blanks']==[1] and rows['г']['blanks']==[0]
    assert item(task.id,'б').expected==['70']


def test_multiplication_columns_accept_both_factor_orders():
    i=item('2026-12-w1-d1-t2')
    for first,turned in [('4 · 7','7 * 4'),('7x4','4 х 7'),('7·4','7·4')]:
        assert check(i,['4','7',first,turned,'28'])
    assert not check(i,['4','7','2*14','7*4','28'])
    assert not check(i,['4','7','4*7','4*7','27'])
    family=item('2026-12-w1-d1-t4')
    assert check(family,['9*8=72','72/8=9','72/9=8'])
    assert not check(family,['8*9=72','72/9=8','72/8=9'])


def test_factorizations_are_computed_and_prime_factorizations_finish():
    i=item('2026-12-w1-d1-t7')
    for product in ('9*4','6 · 6','2x2x3x3','1 * 36','2² · 3²','2^2 * 3^2'):
        assert check(i,['30 + 6',product])
    for product in ('30+6','36','3*13','0*36','-2*-18'):
        assert not check(i,['30+6',product])
    assert not check(i,['20+16','6*6'])
    prime=lookup()[1]['2026-12-w4-d3-t6'][1].items[0]
    assert check(prime,['80+4','7 * 3 * 2 * 2'])
    assert check(prime,['80+4','2² * 3 * 7'])
    for product in ('4*3*7','1*2*2*3*7','80+4','2*2*3*5'):
        assert not check(prime,['80+4',product])


def test_mark_and_yes_no_cells():
    i=item('2026-12-w1-d1-t5')
    assert check(i,['✓','']) and check(i,['да','нет'])
    assert not check(i,['✓','✓']) and not check(i,['',''])
    i=item('2026-12-w4-d3-t3','б')
    assert check(i,['нет (это сумма)','нет'])
    assert not check(i,['да','нет'])


def test_theory_is_its_own_screen_and_available_on_paper(client):
    token=login_as(client);day='2026-12-w1-d1'
    client.post(f'/day/{day}/skip-warmup',data={'csrf':token})
    for mode in ('site','paper'):
        response=client.post(f'/day/{day}/mode',data={'csrf':token,'mode':mode})
        assert response.status_code==200
        text=response.text
        assert 'Как называются числа.' in text
        if mode=='site':
            assert 'Прочитал, к заданиям' in text and 'class="answer-form"' not in text
            assert 'id="2026-12-w1-d1-t2"' not in text
            assert text.count('class="lesson-section"')==1
        else:
            assert '<summary>Теория дня</summary>' in text and 'class="answer-form"' not in text
    assert '<table' in render_prose('| A | B |\n|---|---|\n| 1 | 2 |')
    assert 'segment-bar' in render_prose('[ОТРЕЗКИ Петя: 20; Вася: 15 (на 5 меньше)]')


def test_table_keys_stay_private_until_two_failed_attempts_and_repeat(client):
    token=login_as(client);day='2026-12-w1-d1';i=item(day+'-t2')
    client.post(f'/day/{day}/skip-warmup',data={'csrf':token})
    client.post(f'/day/{day}/mode',data={'csrf':token,'mode':'site'})
    original=i.key;i.key='PRIVATE_V3_TABLE_KEY'
    try:
        for block in (0,1,2):
            text=client.get(f'/day/{day}?step=lesson&block={block}').text
            assert i.key not in text and 'validators' not in text and 'expected' not in text
        url='/api/item/'+i.id;headers={'X-CSRF-Token':token};values=['0']*len(i.fields)
        response=client.post(url,json={'values':values},headers=headers)
        assert response.json()['correct']==0 and 'solution' not in response.json()
        assert i.key not in client.get(f'/day/{day}?step=lesson&block=1').text
        response=client.post(url,json={'values':values},headers=headers)
        assert response.json()['solution']==i.key
        with Session.begin() as db:
            r=db.scalar(select(Review).where(Review.item_id==i.id));rid=r.id;r.due=today().isoformat()
        assert i.key not in client.get('/reviews').text
        response=client.post(f'/api/review/{rid}',json={'values':i.expected},headers=headers)
        assert response.json()['correct'] is True
    finally:i.key=original


def test_empty_mark_cell_is_accepted_by_api(client):
    token=login_as(client);day='2026-12-w1-d1';i=item(day+'-t5')
    client.post(f'/day/{day}/skip-warmup',data={'csrf':token})
    client.post(f'/day/{day}/mode',data={'csrf':token,'mode':'site'})
    response=client.post('/api/item/'+i.id,json={'values':['✓','']},headers={'X-CSRF-Token':token})
    assert response.status_code==200 and response.json()['correct']==1


def test_trial_checks_numeric_cell_before_tutor_and_during_repetition(client):
    from dataclasses import asdict
    token=login_as(client);i=item('2026-12-w3-d1-t2')
    assert i.validators==['manual','number']
    assert check(i,['23 · 4 = 92','5']) is False
    assert check(i,['23 · 4 = 92','4']) is None
    with Session.begin() as db:
        from app.db import User
        user=db.scalar(select(User).where(User.role=='student'))
        r=Review(user_id=user.id,item_id=i.id,due=today().isoformat(),snapshot=json.dumps(asdict(i)))
        db.add(r);db.flush();rid=r.id
    headers={'X-CSRF-Token':token}
    response=client.post(f'/api/review/{rid}',json={'values':['23 · 4 = 92','5']},headers=headers)
    assert response.json()['correct'] is False and response.json()['done'] is False
    response=client.post(f'/api/review/{rid}',json={'values':['23 · 4 = 92','4']},headers=headers)
    assert response.json()=={'correct':None,'done':True}
    with Session() as db:assert db.get(Review,rid).waiting==1
