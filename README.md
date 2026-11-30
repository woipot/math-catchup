# Математика 5–7: восстановление базы

Программа восстановления базы по математике 5–7 классов: годовой план,
диагностика, рабочие листы декабря и сайт-журнал для ученика и репетитора.
На сайте можно пройти разминку, выбрать бумагу или ввод ответов, сдать день
с самооценкой, загрузить фото и повторить ошибки. ИИ даёт подсказки по шагам.
«Саша» в иллюстрациях — демонстрационный профиль.

## Структура

| Путь | Содержимое |
| --- | --- |
| `План_на_год.md`, `.pdf` | Программа на год |
| `Диагностика/` | Исходник диагностики, лист ученика и репетитора |
| `2026-12_Декабрь/` | Содержание недель, недельные PDF, ответы, `Дни/` |
| `_src/december/` | Детерминированный движок, генераторы, аудит вёрстки |
| `_src/build_year_plan.py`, `_src/build_diagnostic.py` | Сборщики плана и диагностики |
| `site/` | FastAPI, SQLite, интерфейс, тесты, Telegram-бот |
| `docker/`, `scripts/` | Изолированный Codex, PDF, перенос данных, проверки |
| `.data/` | Локальные SQLite, uploads, backups; исключены из git |
| `_private/` | Личные заметки; исключены из git |

История прежнего репозитория сайта сохранена без squash через `git subtree`
под префиксом `site/`. Ветка проекта — `main`.

## Локальный запуск

Нужны Docker Desktop с Compose v2. Все команды выполняются из корня.

```sh
cp .env.example .env
mkdir -p .data .codex-empty
docker compose up -d --build
```

Сайт: **http://localhost:8410**. Первый репетитор:

```sh
docker compose exec site python -m app.cli create-tutor
docker compose exec site python -m app.cli create-student --login <логин> --name "<Имя>"
```

Для отдельной демонстрационной установки вместо этого:

```sh
docker compose exec site python -m app.cli create-demo --credentials-file /data/.local-test-credentials
docker compose cp site:/data/.local-test-credentials site/.local-test-credentials
chmod 600 site/.local-test-credentials
```

Пароли генерируются, в репозиторий не попадают. Повторный `create-demo`
существующие учётки не перезаписывает. Для старой локальной установки сначала
выполните перенос тома из [DEPLOY.md](DEPLOY.md).

`DATA_PATH` задаёт общий каталог SQLite, `uploads/`, `backups/`.
По умолчанию это `./.data`. Telegram без токена молчит; сайт продолжает работать.
Для Codex укажите `CODEX_HOME_PATH` на папку с выполненным входом ChatGPT.
Она монтируется только в `ai`, только для чтения. Авторизационные файлы
не включаются в образы. `AI_PROVIDER=off` отключает ИИ, `openai` использует
`OPENAI_API_KEY`, `codex` — установленный Codex CLI 0.162.0.

## PDF

```sh
docker compose run --rm pdf all
docker compose run --rm pdf week 1
docker compose run --rm pdf plan
docker compose run --rm pdf diagnostics
```

`all` собирает недели, дни, каникулы, план и диагностику. `week N` собирает
неделю и её отдельные дни. Результаты пишутся в учебные папки проекта.
Для контейнера используются Chromium и Liberation Sans с кириллицей.
Движок проверяет арифметику, сохранность заданий, переполнение, поля,
отсутствие ответов в ученических PDF и соответствие HTML/PDF.
Дополнительно `all` сверяет **40 PDF / 170 страниц** с принятым эталоном.
Все страницы растеризуются для визуальной проверки; временные PNG игнорируются.

На Mac можно пользоваться `_src/.venv` с зависимостями из
`docker/pdf/requirements.txt`; путь к Chrome задаётся `CHROME_BIN`
(совместим и `DECEMBER_CHROME`). Без переменной используется системный Chrome.
Пути к шрифтам ReportLab: `PDF_FONT_DIR` для Linux; по умолчанию — Arial macOS.

## Проверки

```sh
docker compose exec -T site python -m app.cli check-content
docker compose run --rm --no-deps site python -m pytest -q -p no:cacheprovider
docker compose run --rm --entrypoint python pdf -m pytest -q -p no:cacheprovider _src/december
docker compose build ai
docker run --rm --network none --read-only --user 10001:10001 \
  --tmpfs /tmp:rw,exec,size=128m,mode=1777 \
  -v "$PWD/docker/ai:/tests:ro" -w /tests math-journal-ai \
  python -m unittest discover -s . -p 'test_*.py' -v
./site/scripts/local-qa.sh
```

Последняя команда выполняет pytest и оба браузерных сценария Playwright
(сайт, бумага): разминка, режим, ответы, сдача с оценкой, фото,
проверка репетитора, повторение ошибок, мобильная и широкая раскладка.
Тесты используют отдельную SQLite; E2E сбрасывает только `qa_student`.
Node-зависимости устанавливаются локально в `site/node_modules`.
Тесты бота проверяют тексты, транзакционную очередь, повторы, allowlist,
расписание с подменой времени; реальных запросов в Telegram нет.
Тесты `ai-egress` поднимают фиктивный upstream на loopback, проверяют allowlist,
CONNECT, передачу байтов и отказ без прямого обхода. Для серверов с ограниченным
выходом см. раздел «Сервер без прямого доступа к Telegram/OpenAI» в [DEPLOY.md](DEPLOY.md).

Проверка HTTPS через временный Caddy (`tls internal`), входа, Secure-cookie,
фото 8 МиБ/пакета из 10 фото и доверия к прокси:

```sh
./scripts/check-proxy.sh
python3 scripts/test-set-secret.py
```

Используются отдельные контейнеры, сеть и том, которые удаляются после проверки.
Рабочая `.env` и данные сайта в эти тесты не подключаются.

## Развёртывание и лицензии

[Отчёт локальной приёмки](REPORT.md) содержит результаты тестов и ответы ИИ.
[Дополнение dc-bridge](deploy/REPORT-dc-bridge.md) — HTTPS-прокси, лимиты фото,
доверенные чаты и результаты локальной проверки Caddy.

[DEPLOY.md](DEPLOY.md) описывает RAID `/data/math-site`, uid 10001,
перенос старого тома, резервные копии, HTTPS, Telegram и вход Codex.
Внешний HTTPS принимает Caddy на dc-bridge, далее — WireGuard до antonesa.
ID чата бот показывает по `/help`; доверенные роли задаются в
`TELEGRAM_ALLOWED_CHATS`. Секреты вводятся через `scripts/set-secret.sh`.
Публикация и выполнение серверных команд остаются за координатором.

Код — [MIT](LICENSE). Учебные материалы — [CC BY-NC 4.0](LICENSE-content).
Личные данные и секреты не входят в репозиторий.

## Интерфейс

| Вход | Сегодня |
| --- | --- |
| ![Вход](site/qa/screenshots/preview-login-390.png) | ![Сегодня](site/qa/screenshots/live-today-390.png) |

| Режим занятия | Бумажный лист |
| --- | --- |
| ![Выбор режима](site/qa/screenshots/live-mode-390.png) | ![Бумага](site/qa/screenshots/live-paper-390.png) |

![Блок занятия на сайте](site/qa/screenshots/live-site-block-1-1280.png)

![Кабинет репетитора](site/qa/screenshots/preview-tutor-1280.png)

| Фотографии листа | Повторение ошибок |
| --- | --- |
| ![Фото](site/qa/screenshots/live-paper-photos-390.png) | ![Повторения](site/qa/screenshots/live-scheduled-reviews-390.png) |
