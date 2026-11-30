# Развёртывание после проверки координатором

Команды ниже выполняет координатор **на сервере**, из корня переданного проекта.
В рамках локальной подготовки сервер не изменяется. Нужны Docker и Compose v2,
HTTPS-прокси и домен. Корневой Compose — единственный для всех сервисов.

## Каталог данных на RAID

На antonesa используйте `/data/math-site` на RAID1 `md0`.
Сначала убедитесь, что `/data` действительно смонтирован на RAID (`findmnt /data`),
иначе остановитесь: пустой каталог на системном диске не заменяет RAID.
Администратор создаёт каталог и выдаёт права uid/gid **10001:10001**:

```sh
mkdir -p /data/math-site
chown 10001:10001 /data/math-site
chmod 700 /data/math-site
```

Это серверные административные действия; на Mac sudo и глобальные установки
для проекта не нужны. В `.env`:

```dotenv
DATA_PATH=/data/math-site
CODEX_HOME_PATH=/data/math-codex-login
PUBLIC_URL=https://math.example.org
COOKIE_SECURE=true
BIND_ADDRESS=127.0.0.1
APP_PORT=8410
TZ=Europe/Moscow
AI_PROVIDER=codex
AI_MODEL=gpt-6.1-terra
```

`/data/math-site` содержит `math.sqlite3`, `uploads/`, `backups/`, outbox и
состояние планировщика в SQLite. Локально `DATA_PATH=./.data`.
Каталог Codex отдельный, доступен только `ai`; другие контейнеры его не видят.
Пример домена необходимо заменить реальным доменом пользователя.

## Перенос старого тома `math_site_data`

Остановите **только старый сайт**, чтобы зафиксировать фото и БД на одном
моменте. Не удаляйте том и не используйте `docker compose down -v`.
В старой установке это `site-app-1`; проверьте имя перед выполнением:

```sh
docker stop site-app-1
docker compose build site
mkdir -p .data  # только для локального DATA_PATH
./scripts/migrate-data.sh
```

Скрипт отказывается работать с непустым DATA_PATH. Старый том подключается
только для чтения. Файлы SQLite с WAL копируются во временный каталог назначения;
SQLite Backup API создаёт согласованную новую БД. Копируются uploads и backups,
проверяются integrity_check, число пользователей и наличие каждого фото.
Исходный том сохраняется для отката. Скрипт работает от uid 10001;
назначение должно быть доступно этому uid. После успешного переноса:

```sh
docker compose -f docker-compose.yml up -d --build
docker compose -f docker-compose.yml exec -T site python -m app.cli check-content
```

Откройте фото в кабинете репетитора и проверьте демо/рабочие аккаунты.
При откате остановите новые `site` и `bot`, затем запустите прежний контейнер.
Данные, введённые после миграции, автоматически в старый том не возвращаются.

## Codex CLI и ChatGPT

В образе `ai` закреплён `@openai/codex@0.162.0`. В этой версии проверены
`codex exec --sandbox read-only --ephemeral --ignore-user-config --ignore-rules`
и `codex login --device-auth`. Официальный [справочник CLI](https://developers.openai.com/codex/cli/reference)
описывает эти режимы. Используется модель `AI_MODEL`; доступ зависит от аккаунта.
Поддержку модели проверяйте на реальном аккаунте, а не по одному названию.

Создайте **отдельный пустой** каталог логина, принадлежащий 10001:

```sh
mkdir -p /data/math-codex-login
chown 10001:10001 /data/math-codex-login
chmod 700 /data/math-codex-login
```

Укажите этот путь в `.env`, затем выполните однократный интерактивный вход.
Для команды login каталог явно монтируется с записью; обычный сервис использует ro:

```sh
docker compose -f docker-compose.yml up -d ai-egress
docker compose -f docker-compose.yml run --rm --no-deps \
  -v /data/math-codex-login:/login:rw ai codex login --device-auth
docker compose -f docker-compose.yml up -d ai
```

Codex покажет адрес и код устройства: пользователь завершает вход в своём браузере.
Не вставляйте коды и содержимое auth-файлов в git, отчёты или чат.
На Mac можно задать `CODEX_HOME_PATH` на существующую `~/.codex` без копирования.
Проверка статуса без раскрытия секретов:

```sh
docker compose exec -T ai codex login status
```

Контейнер `ai` не получает каталог сайта, SQLite, uploads или исходники заданий.
Сайт передаёт ему только публичный текст задания, правила и историю диалога,
без ключей ответов. Каждый вызов получает пустую временную папку и отдельное
служебное CODEX_HOME в tmpfs, содержащее ссылку на read-only логин.
Пользовательский config, правила, MCP, плагины и hooks не загружаются.
Shell/unified_exec, браузерные и другие опасные инструменты выключены флагами
проверенной схемы конфигурации. Sandbox read-only включён; обход sandbox не используется.

У `ai` только внутренние Docker-сети. Наружу можно выйти через `ai-egress`,
который разрешает CONNECT:443 только к `chatgpt.com`, `api.openai.com`,
`auth.openai.com`. Секретов и тома логина у прокси нет. Порты `ai` не публикуются.
Лимит — два вызова одновременно; третий сразу получает понятный статус занятости.
Процесс Codex прерывается через 60 секунд целиком с дочерними процессами.

Read-only логин не обновляет исходный auth при обновлении сессии: если истёк вход
или изменились условия аккаунта, повторите login в серверной папке с записью.
Работа сайта, сдача дней и фото от ИИ не зависят.
`AI_PROVIDER=openai` сохраняет Responses API; `OPENAI_API_KEY` передаётся только сайту.
`AI_PROVIDER=off` полностью отключает запросы ИИ. Лимит сообщений задаётся
`AI_DAILY_LIMIT`, уровни 1–4 сохраняются в chats.hint_level и видны в сводке дня.

## Telegram

Заполните `.env`:

```dotenv
TELEGRAM_BOT_TOKEN=
TELEGRAM_TUTOR_CHAT_ID=
TELEGRAM_STUDENT_CHAT_ID=
NOTIFY_REMINDER_TIME=20:00
NOTIFY_WEEKLY=sun 19:00
TZ=Europe/Moscow
PUBLIC_URL=https://math.example.org
```

Токен выдаётся BotFather. Бот отвечает только ID из этих переменных.
Чтобы узнать ещё не разрешённый ID, остановите bot, отправьте ему `/start`,
затем выполните одноразовую команду, которая выводит только ID и никому не отвечает:

```sh
docker compose stop bot
# Теперь отправьте /start боту из Telegram, затем:
docker compose run --rm --no-deps bot python -m app.bot chat-ids
```

Впишите ID в `.env`, запустите `docker compose up -d bot site` и повторите `/start`.
Теперь бот ответит `Ваш chat id: …`. Это сохраняет правило молчания для чужих чатов.
При использовании одного необязательного чата ученика предполагается один ученик.
Без токена процесс бота просто ждёт и не делает сетевых запросов.

События: завершение разминки, выбранный режим, сдача дня **после формы оценки**,
напоминание о неначатом назначенном дне, недельная сводка. Время — локальное TZ.
Если бот запущен после заданного часа, событие текущего дня всё равно создаётся;
ключ события предотвращает повторное планирование при перезапуске.
Напоминание ученику ведёт на ученический день, репетитору — в его кабинет.
Недельные минуты считаются по сданным дням, точность — по первой попытке.
Для проверки недели отмечается сдана ли контрольная, точность или бумажные оценки.

Outbox записывается в одной транзакции со сдачей дня/разминкой. Уникальный ключ
`event_key + chat_id` подавляет повторные события; короткая транзакция SQLite
захватывает запись в аренду на две минуты. Сетевой запрос выполняется без
блокировки БД сайта; после падения worker запись вернётся в обработку.
Ошибки повторяются с задержкой до часа, учитывается Telegram retry_after,
неотправленные записи не удаляются. В логи не записываются токен или URL Telegram.

**Граница гарантии:** у Telegram sendMessage нет клиентского ключа идемпотентности.
При падении после фактической доставки, до фиксации message_id в SQLite, или при
сетевом таймауте после приёма Telegram возможен единичный дубль. Приоритет очереди —
сохранение уведомления и повторная доставка. Абсолютное exactly-once здесь недостижимо
без изменения протокола; тесты покрывают дедупликацию событий и обычные повторы.

## HTTPS и эксплуатация

На сервере используйте `-f docker-compose.yml`, чтобы исключить Mac override,
который устанавливает COOKIE_SECURE=false. Направьте HTTPS reverse proxy домена
на `127.0.0.1:8410`. Разрешите загрузки до 90 MiB и таймаут ответа не менее 70 с;
сайт сам ограничивает фото и проверяет тип, размер и права доступа.
Передавайте Host, X-Forwarded-Proto; доверенный proxy по умолчанию 127.0.0.1.
Если proxy находится в контейнере, настройте доверенный адрес в команде uvicorn
под свою сеть. Не публикуйте внутренние порты ai/bot/SQLite.

```sh
docker compose -f docker-compose.yml ps
docker compose -f docker-compose.yml logs --tail 80 site bot
docker compose -f docker-compose.yml exec site python -m app.cli create-tutor
```

Старт сайта добавляет новые таблицы и nullable-колонки к прежней SQLite,
сохраняя аккаунты, ответы, расписание и фото. Не запускайте E2E на рабочем сервере:
он намеренно сбрасывает демонстрационного qa_student.

## Резервные копии и восстановление

Сайт ежедневно создаёт SQLite Backup API-снимок в
`DATA_PATH/backups/math-YYYY-MM-DD.sqlite3`, хранит 30 ежедневных копий.
Для полной резервной копии нужны **и БД, и uploads**. RAID защищает от отказа
диска; отдельная копия вне массива нужна для восстановления после удаления/сбоя.
Пример согласованного локального архива на том же RAID (дополнительно перенесите
его в своё независимое хранилище):

```sh
docker compose stop site bot
docker compose run --rm --no-deps site python -m app.cli backup
docker compose run --rm --no-deps --entrypoint python site -c '
from app.config import DATA
import tarfile
from datetime import datetime
p=DATA/"backups"/("full-"+datetime.now().strftime("%Y%m%dT%H%M%S")+".tar.gz")
with tarfile.open(p,"w:gz") as archive:
    archive.add(DATA/"math.sqlite3",arcname="math.sqlite3")
    if (DATA/"uploads").exists(): archive.add(DATA/"uploads",arcname="uploads")
print(p)
'
docker compose up -d site bot
```

Для восстановления дневной БД:

```sh
./site/scripts/restore.sh /data/backups/math-YYYY-MM-DD.sqlite3
```

Скрипт останавливает site/bot, проверяет снимок и сохраняет `before-restore-*`
в той же папке, затем поднимает сервисы. Фото берутся из соответствующей полной
копии. Восстановление старой БД возвращает и состояние outbox: уже полученные
сообщения после отката БД могут прийти повторно.

Секреты `.env`, `.local-test-credentials`, auth-файлы, SQLite, логи и `_private/`
игнорируются git. Не подключайте корень проекта целиком к runtime-сайту:
Compose монтирует только нужные учебные каталоги.
