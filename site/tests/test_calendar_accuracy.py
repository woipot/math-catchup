"""Calendar scores must be computed from saved results, including legacy days."""
from sqlalchemy import select

from app import main, services
from app.content import Item, Task
from app.db import Session, DayLog, Attempt, PaperMark
from .conftest import login_as
from .test_lesson_flow import lesson


def attempt(uid, day, task, item, correct, number=1):
    return Attempt(user_id=uid, day_id=day.id, task_id=task.id,
                   item_id=item.id, number=number, value='["42"]',
                   correct=correct, topic=item.topic)


def test_calendar_reads_saved_second_day_without_resubmission(client):
    days = main.catalog()
    first_day = days['2026-12-w1-d1']
    second_day = days['2026-12-w1-d2']
    first_task = next(t for t in first_day.tasks if not t.bonus)
    checked = [(t, i) for t in second_day.tasks if not t.bonus for i in t.items][:3]
    assert len(checked) == 3
    with Session.begin() as db:
        # Old submitted rows are enough; no new submit or score backfill is needed.
        db.add(DayLog(user_id=2, day_id=first_day.id, mode='site',
                      submitted='2026-12-01T10:00:00+00:00', minutes=30))
        db.add(DayLog(user_id=2, day_id=second_day.id, mode=None,
                      submitted='2026-12-02T10:00:00+00:00', minutes=45))
        db.add(attempt(2, first_day, first_task, first_task.items[0], 1))
        for (task, item), correct in zip(checked, (0, 1, None)):
            db.add(attempt(2, second_day, task, item, correct))
            db.add(attempt(3, second_day, task, item, 1))
        task, item = checked[0]
        db.add(attempt(2, second_day, task, item, 1, number=2))
    with Session() as db:
        rows = {r['day'].id: r for r in services.progress(db, 2, '2026-12')['rows']}
        assert rows[first_day.id]['accuracy'] == 100
        assert rows[second_day.id]['accuracy'] == 50
    for login, path in (('student', '/today'), ('tutor', '/tutor/student/2')):
        client.cookies.clear()
        login_as(client, login)
        response = client.get(path + '?month=2026-12')
        assert response.status_code == 200
        assert 'class="cal-score has-errors">50&nbsp;%</strong>' in response.text
        assert '<small>45 мин</small>' in response.text
    with Session() as db:
        saved = db.scalar(select(DayLog).where(DayLog.user_id == 2, DayLog.day_id == second_day.id))
        assert saved.submitted == '2026-12-02T10:00:00+00:00'


def test_calendar_excludes_bonus_and_unchecked_required_items(lesson):
    day = lesson.day
    task = lesson.work
    bonus = Task(day.id + '-bonus', 100, 'Бонус', 'Бонус',
                 [Item(day.id + '-bonus-i1', '', '1 + 1')], bonus=True)
    day.sections.append({'title': 'Бонус', 'blocks': [{'kind': 'task', 'task': bonus}]})
    with Session.begin() as db:
        db.add(DayLog(user_id=2, day_id=day.id, mode='site',
                      submitted='2026-12-03T10:00:00+00:00', minutes=45))
        db.add(attempt(2, day, task, task.items[0], 1))
        db.add(attempt(2, day, task, task.items[1], None))
        db.add(attempt(2, day, bonus, bonus.items[0], 0))
        row = next(r for r in services.progress(db, 2, '2026-12')['rows'] if r['day'].id == day.id)
        assert row['accuracy'] == 100
        assert row['total'] == 6
        pending = db.scalar(select(Attempt).where(Attempt.item_id == task.items[1].id))
        pending.correct = 0
        db.flush()
        row = next(r for r in services.progress(db, 2, '2026-12')['rows'] if r['day'].id == day.id)
        assert row['accuracy'] == 50


def test_saved_paper_day_waits_for_marks_then_shows_weighted_score(lesson):
    day = list(lesson.days.values())[1]
    required = [t for t in day.tasks if not t.warmup]
    required[1].items.append(Item(required[1].id + '-iв', 'в', '2 + 2'))
    with Session.begin() as db:
        db.add(DayLog(user_id=2, day_id=day.id, mode='paper',
                      submitted='2026-12-09T10:00:00+00:00', minutes=35))
    c = lesson.client
    for login, path in (('student', '/today'), ('tutor', '/tutor/student/2')):
        c.cookies.clear()
        login_as(c, login)
        assert 'Ждёт оценки' in c.get(path + '?month=2026-12').text
    with Session.begin() as db:
        for task, result in zip(required, ('correct', 'partial')):
            db.add(PaperMark(user_id=2, day_id=day.id, task_id=task.id, result=result))
        # Online answers made before choosing paper must not replace tutor marks.
        db.add(attempt(2, day, required[0], required[0].items[0], 0))
    for login, path in (('student', '/today'), ('tutor', '/tutor/student/2')):
        c.cookies.clear()
        login_as(c, login)
        html = c.get(path + '?month=2026-12').text
        assert 'Ждёт оценки' not in html
        assert 'class="cal-score has-errors">70&nbsp;%</strong>' in html
        assert '<small>35 мин</small>' in html
