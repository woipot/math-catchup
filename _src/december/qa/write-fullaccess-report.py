"""Acceptance inventory for the completed local build and visual inspection."""
import hashlib
import json
from pathlib import Path
import pypdfium2 as pdfium

ROOT=Path(__file__).resolve().parents[3]
QA=Path(__file__).resolve().parent
site=ROOT/'site'
reports=[json.loads((QA/f'week{n}/report.json').read_text()) for n in range(1,5)]
for report in reports:
    source=ROOT/'2026-12_Декабрь'/f'Неделя_{report["week"]}_содержание.md'
    assert hashlib.sha256(source.read_bytes()).hexdigest()==report['source_sha256']
    assert not report['audit']['discrepancies']
    assert not report.get('holiday_audit',{}).get('discrepancies',[])
for path in QA.glob('week*/*-layout.json'):
    assert not json.loads(path.read_text())['errors'],path
days=list((QA/'days').glob('Н*.json'))+list((QA/'days').glob('К*.json'))
assert len(days)==28
for path in days:assert not json.loads(path.read_text())['layout']['errors'],path
files=sorted((ROOT/'2026-12_Декабрь').glob('*.pdf'))+sorted((ROOT/'2026-12_Декабрь/Дни').glob('*.pdf'))+[ROOT/'План_на_год.pdf']+sorted((ROOT/'Диагностика').glob('*.pdf'))
outputs=[]
for path in files:
    with pdfium.PdfDocument(path) as pdf:
        texts=[pdf[i].get_textpage().get_text_range() for i in range(len(pdf))]
        assert all(len(text.strip())>=90 for text in texts),path
        if 'ответы' in path.name:assert '⚠' not in '\n'.join(texts),path
        outputs.append({'pdf':str(path.relative_to(ROOT)),'pages':len(pdf),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
pdf_inventory=json.loads((QA/'fullaccess-review/inventory.json').read_text())
assert sum(len(r['members']) for r in pdf_inventory)==sum(r['pages'] for r in outputs)==140
for sheet in pdf_inventory:
    for member in sheet['members']:
        assert hashlib.sha256((ROOT/member['png']).read_bytes()).hexdigest()==member['sha256']
previews=json.loads((site/'qa/preview-layout-results.json').read_text())
assert len(previews)==42 and all(r['scroll']<=r['width'] and r['blocks']<=1 for r in previews)
e2e=json.loads((site/'qa/e2e-result.json').read_text())
assert e2e['passed'] and 'student scheduled reviews' in e2e['checked']
assert all(abs(r['before']-r['after'])<=1 for r in e2e['scrollChecks'])
site_inventory=json.loads((QA/'site-review/inventory.json').read_text())
for sheet in site_inventory:
    for member in sheet['members']:
        assert hashlib.sha256((site/'qa/screenshots'/member['file']).read_bytes()).hexdigest()==member['sha256']
data={'outputs':outputs,'pdf_pages_visually_reviewed':140,'pdf_review':pdf_inventory,'site_review':site_inventory,'pytest':79,'engine_tests':21,'e2e_scenarios':2,'preview_sizes':[390,1280],'preview_screens':len(previews)+2,'live_screens':len(e2e['screenshots']),'open_issues':[]}
(QA/'fullaccess-acceptance.json').write_text(json.dumps(data,ensure_ascii=False,indent=2))
text='''# Приёмка PDF и сайта · 30 ноября 2026

Все обязательные проверки завершились с кодом 0. Сайт оставлен работающим: http://localhost:8410.

## Исправления

- PDF: `display: flow-root` изолирует поля контента и устраняет схлопывание отступов, которое создавало лишнюю почти пустую страницу при печати. В первом дне недели 1 подобрано число колонок: задания и бонусы целиком помещаются в три страницы. Порог аудита, проверки границ и колонтитулов, запрет разрыва заданий и проверки пустых страниц сохранены.
- В неделе 4 добавлено место для письменных ответов в заданиях на множители. Место под каждое дерево сохранено.
- Аудит задачи Н4·Д5 №5 сохраняет скобки самого выражения и отделяет их от пояснения «или …». Проверяются четыре двойки, допустимые знаки и вычисленное значение. В PDF ответов и ключе сайта нет ложной ⚠. Добавлены проверки неверных вариантов.
- Сайт: прекращается незавершённая плавная прокрутка при отправке ответа; проверка положения страницы по-прежнему допускает максимум 1 пиксель.
- Ученик сразу видит будущие повторения после ✗ репетитора, вместе с датой. Задания с ✓ в эту очередь не добавляются; доступ к решению повторения открывается в назначенный день. Проверены отсутствие ключей в публичном HTML и изоляция учеников.
- Главная до начала месяца предлагает первый открытый день, сохраняет приоритет сегодняшнего занятия и последнего пропущенного дня.
- Исправлены расстояние после ссылки «назад», ссылки на фотографии в автономных превью и ожидание загрузки большого фото. Chrome запускается без `--single-process` и `--no-sandbox`; отключение GPU устраняет артефакты длинных скриншотов.

## Проверки

| Проверка | Результат |
|---|---:|
| `_src/.venv/bin/python _src/december/build.py --all` | код 0 |
| `_src/.venv/bin/python _src/december/build.py --days` | код 0 |
| Тесты движка PDF (`unittest discover`) | 21 / 21 |
| `docker compose up -d --build` | код 0, app healthy |
| `docker compose exec -T app python -m pytest -p no:cacheprovider` | 79 / 79 |
| `node qa/e2e.cjs`, системный Google Chrome | 2 / 2 сценария |
| `node qa/capture-previews.cjs` | 42 экрана + 2 поворота фото |

E2E: разминка → сайт → последовательные блоки → сдача; разминка → бумага → обязательное фото → сдача → репетитор ✓/✗ → комментарии и будущие повторения у ученика. Также проверены черновик при смене режима, запрет сдачи бумаги без фото, поворот фото, очередь проверки и источник статистики.

Логи: `_src/december/qa/fullaccess-build-all.log`, `fullaccess-build-days.log`, `fullaccess-engine-tests.log`; `site/qa/fullaccess-pytest.log`, `fullaccess-e2e.log`, `fullaccess-previews.log`. Проверки относятся к итоговым файлам, а не к старым отчётам v2 с незавершённой приёмкой.

## Страницы PDF

Всего 40 PDF, 140 страниц. Число страниц каждого файла проверено по самому PDF.

| PDF | Страниц |
|---|---:|
'''
text+='\n'.join(f'| [{r["pdf"]}]({r["pdf"]}) | {r["pages"]} |' for r in outputs)
text+='''

## Личный визуальный просмотр

Просмотрены все 140 PNG: недели 1–4 (ученик и ответы), каникулы (8), все 28 дневных PDF (58 страниц), годовой план (6), диагностика ученика и репетитора (2 + 2). Проверены бонус-рамки, «Приём дня», надстрочные степени, таблица квадратов, сетка 3×3, поля под деревья, столбики и уголки, обложки с «Как работаем» и «Проверил себя», колонтитулы и последовательность заданий.

Просмотрены превью 390/1280: вход, сегодня и календарь, разминка и таблица-тренажёр, выбор режима, отсутствие PDF, бумага без фото и с фото, новая тема, тренировка, повторение, письменные вычисления, сдача сайта, сдача бумаги без фото и с фото, обратная связь, кабинет репетитора, журнал/прогресс/расписание ученика, проверка дня, ошибки, помощь и поворот фотографии. Дополнительно просмотрены все живые E2E-экраны, включая бонус, очередь проверки, отметки ✓/✗ и запланированные повторения.

Контактные листы и SHA-256 каждого просмотренного PNG: `_src/december/qa/fullaccess-review/`, `_src/december/qa/site-review/`. Машиночитаемая ведомость: `_src/december/qa/fullaccess-acceptance.json`.

## Открытые замечания

Блокирующих и визуальных замечаний нет. В pytest остаётся одно предупреждение зависимости Starlette об устаревшем псевдониме AnyIO; все тесты проходят. ИИ-помощник в локальной конфигурации не подключался, запросы во внешние ИИ-сервисы не отправлялись.

Исходные Markdown, `План_на_год.md`, диагностика, `Ревизия_*.md` и `Архив/` не редактировались. Сборка сверила SHA-256 своих исходников до и после генерации. Контейнеры и тома вне compose-проекта site не изменялись. SSH, деплой и push не выполнялись. Учётки сохранены в игнорируемом `site/.local-test-credentials` с правами 600.
'''
(ROOT/'Приёмка_2026-11-30.md').write_text(text)
print(f'Acceptance: {len(outputs)} PDFs, 140 pages; 79 pytest; 21 engine; 2 E2E scenarios; {len(previews)+2} preview and {len(e2e["screenshots"])} live screenshots')
