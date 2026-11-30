"""Server-side control locks, optional completion, errors, and schedule migration."""
import json
from sqlalchemy import select
from app.content import lookup
from app.db import Session,Attempt,Review,Schedule,Chat
from app.services import progress,schedule_for
from .conftest import login_as

def test_control_help_is_disabled_and_rejected(client):
    token=login_as(client)
    control=[t for d in lookup()[0].values() for t in d.tasks if t.control]
    for t in control:
        assert client.get('/help/'+t.id).status_code==403
        r=client.post('/api/help/'+t.id,json={'message':'Объясни'},headers={'X-CSRF-Token':token})
        assert r.status_code==403
    with Session() as db:assert not list(db.scalars(select(Chat)))
    day=lookup()[0]['2026-12-w4-d4']
    client.post(f'/day/{day.id}/skip-warmup',data={'csrf':token})
    client.post(f'/day/{day.id}/mode',data={'csrf':token,'mode':'site'})
    html=client.get(f'/day/{day.id}?step=lesson').text
    assert 'Подсказки ИИ сегодня не работают' in html and 'class="help-link" disabled' in html

def test_bonus_does_not_block_completion_but_error_is_repeated(client):
    token=login_as(client);day=lookup()[0]['2026-12-w1-d1']
    client.post(f'/day/{day.id}/skip-warmup',data={'csrf':token})
    client.post(f'/day/{day.id}/mode',data={'csrf':token,'mode':'site'})
    with Session.begin() as db:
        for t in day.tasks:
            if t.bonus:continue
            for i in t.items:db.add(Attempt(user_id=2,day_id=day.id,task_id=t.id,item_id=i.id,number=1,value=json.dumps(i.expected),correct=1,topic=i.topic))
    response=client.post(f'/day/{day.id}/submit',data={'csrf':token,'feeling':'легко','minutes':'45'},follow_redirects=False)
    assert response.status_code==303
    with Session() as db:
        row=next(r for r in progress(db,2,'2026-12')['rows'] if r['day'].id==day.id)
        assert row['status']=='done' and row['count']==row['total']
    item=next(i for t in day.tasks if t.bonus for i in t.items if i.kind=='number')
    for value in ['9999',item.expected[0]]:
        r=client.post('/api/item/'+item.id,json={'values':[value]},headers={'X-CSRF-Token':token});assert r.status_code==200
    with Session() as db:
        assert db.scalar(select(Review).where(Review.item_id==item.id,Review.user_id==2))
        rows=list(db.scalars(select(Attempt).where(Attempt.item_id==item.id)));assert [r.correct for r in rows]==[0,1]
        assert next(r for r in progress(db,2,'2026-12')['rows'] if r['day'].id==day.id)['status']=='done'

def test_legacy_holiday_date_migrates_and_tutor_override_survives(client):
    with Session.begin() as db:
        row=db.scalar(select(Schedule).where(Schedule.user_id==2,Schedule.day_id=='2026-12-w5-d4'))
        row.date='2026-12-31';row.source_date=None;row.access='auto'
    with Session.begin() as db:
        assert schedule_for(db,2)['2026-12-w5-d4'].date=='2027-01-03'
        row=schedule_for(db,2)['2026-12-w5-d4'];row.date='2027-01-06'
    with Session.begin() as db:assert schedule_for(db,2)['2026-12-w5-d4'].date=='2027-01-06'
